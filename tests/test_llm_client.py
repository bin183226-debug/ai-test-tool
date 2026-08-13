"""OpenAI/Claude 适配层的纯 Mock 可靠性测试。"""

import json
import sys
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from core.llm_client import LLMClient
from core.structured_output import StructuredOutputError, StructuredOutputParser
from main import create_llm_client


class FakeResponseError(Exception):
    def __init__(self, status_code, headers=None):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code
        self.response = SimpleNamespace(
            status_code=status_code,
            headers=headers or {},
        )


class APITimeoutError(Exception):
    pass


def _openai_response(content='{"ok": true}'):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _claude_response(content='{"ok": true}'):
    return SimpleNamespace(content=[SimpleNamespace(text=content)])


def _demo_client(**kwargs):
    return LLMClient(provider="demo", **kwargs)


class TestProviderSDKMocks:
    def test_openai_client_receives_timeout_and_disables_sdk_retries(
            self, monkeypatch):
        captured = {}

        class FakeOpenAI:
            def __init__(self, **kwargs):
                captured.update(kwargs)
                self.chat = SimpleNamespace(
                    completions=SimpleNamespace(create=lambda **request: None)
                )

        monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))

        client = LLMClient(
            provider="openai",
            api_key="test-key",
            request_timeout=12.5,
        )

        assert captured == {
            "api_key": "test-key",
            "timeout": 12.5,
            "max_retries": 0,
        }
        assert client.model == "gpt-4o"

    def test_claude_client_receives_timeout_and_disables_sdk_retries(
            self, monkeypatch):
        captured = {}

        class FakeAnthropic:
            def __init__(self, **kwargs):
                captured.update(kwargs)
                self.messages = SimpleNamespace(create=lambda **request: None)

        monkeypatch.setitem(
            sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeAnthropic)
        )

        client = LLMClient(
            provider="claude",
            api_key="test-key",
            request_timeout=9,
        )

        assert captured == {
            "api_key": "test-key",
            "timeout": 9,
            "max_retries": 0,
        }
        assert client.model == "claude-sonnet-4-20250514"

    def test_openai_chat_uses_mock_sdk_and_expected_messages(self):
        requests = []
        client = _demo_client(max_retries=0)
        client.provider = "openai"
        client.model = "mock-openai"
        client.client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kwargs: (
                        requests.append(kwargs) or _openai_response("openai-result")
                    )
                )
            )
        )

        result = client.chat("system", "user", temperature=0.2)

        assert result == "openai-result"
        assert requests == [{
            "model": "mock-openai",
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "user"},
            ],
        }]

    def test_claude_chat_uses_mock_sdk_and_expected_messages(self):
        requests = []
        client = _demo_client(max_retries=0)
        client.provider = "claude"
        client.model = "mock-claude"
        client.client = SimpleNamespace(
            messages=SimpleNamespace(
                create=lambda **kwargs: (
                    requests.append(kwargs) or _claude_response("claude-result")
                )
            )
        )

        result = client.chat("system", "user", temperature=0.1)

        assert result == "claude-result"
        assert requests == [{
            "model": "mock-claude",
            "max_tokens": 4096,
            "temperature": 0.1,
            "system": "system",
            "messages": [{"role": "user", "content": "user"}],
        }]

    def test_openai_429_is_retried_with_mock_sdk(self):
        sleeps = []
        responses = iter([
            FakeResponseError(429, {"Retry-After": "2"}),
            _openai_response("recovered"),
        ])
        client = _demo_client(max_retries=1, sleep_fn=sleeps.append)
        client.provider = "openai"
        client.model = "mock-openai"

        def create(**kwargs):
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        client.client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=create))
        )

        assert client.chat("system", "user") == "recovered"
        assert sleeps == [2.0]

    def test_claude_timeout_is_retried_with_mock_sdk(self):
        sleeps = []
        responses = iter([APITimeoutError("timeout"), _claude_response("recovered")])
        client = _demo_client(
            max_retries=1,
            retry_base_delay=0.25,
            sleep_fn=sleeps.append,
            random_fn=lambda: 0,
        )
        client.provider = "claude"
        client.model = "mock-claude"

        def create(**kwargs):
            response = next(responses)
            if isinstance(response, Exception):
                raise response
            return response

        client.client = SimpleNamespace(messages=SimpleNamespace(create=create))

        assert client.chat("system", "user") == "recovered"
        assert sleeps == [0.25]


class TestRetryAndRateLimit:
    def test_timeout_is_retried_then_succeeds(self):
        sleeps = []
        calls = []
        client = _demo_client(
            max_retries=2,
            retry_base_delay=0.5,
            retry_max_delay=5,
            sleep_fn=sleeps.append,
            random_fn=lambda: 0,
        )

        def request():
            calls.append(1)
            if len(calls) < 3:
                raise APITimeoutError("timed out")
            return "ok"

        assert client._request_with_retry(request) == "ok"
        assert len(calls) == 3
        assert sleeps == [0.5, 1.0]

    def test_retry_after_header_controls_429_delay(self):
        sleeps = []
        calls = []
        client = _demo_client(
            max_retries=1,
            retry_max_delay=10,
            sleep_fn=sleeps.append,
        )

        def request():
            calls.append(1)
            if len(calls) == 1:
                raise FakeResponseError(429, {"Retry-After": "3"})
            return "ok"

        assert client._request_with_retry(request) == "ok"
        assert sleeps == [3.0]

    def test_retry_after_is_capped(self):
        client = _demo_client(retry_max_delay=8)
        error = FakeResponseError(429, {"retry-after": "120"})

        assert client._retry_delay(error, attempt=0) == 8

    def test_server_error_retries_are_exhausted(self):
        calls = []
        sleeps = []
        client = _demo_client(
            max_retries=2,
            retry_base_delay=1,
            sleep_fn=sleeps.append,
            random_fn=lambda: 0,
        )

        def request():
            calls.append(1)
            raise FakeResponseError(503)

        with pytest.raises(FakeResponseError):
            client._request_with_retry(request)

        assert len(calls) == 3
        assert sleeps == [1, 2]

    def test_client_error_is_not_retried(self):
        calls = []
        client = _demo_client(max_retries=3, sleep_fn=lambda _: None)

        def request():
            calls.append(1)
            raise FakeResponseError(400)

        with pytest.raises(FakeResponseError):
            client._request_with_retry(request)

        assert len(calls) == 1

    def test_minimum_request_interval_rate_limits_calls(self):
        clock = {"value": 100.0}
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            clock["value"] += seconds

        client = _demo_client(
            min_request_interval=2,
            sleep_fn=sleep,
            time_fn=lambda: clock["value"],
        )

        assert client._request_with_retry(lambda: "first") == "first"
        clock["value"] += 0.5
        assert client._request_with_retry(lambda: "second") == "second"

        assert sleeps == [1.5]


class TestStructuredOutputRepair:
    @pytest.mark.parametrize(("raw", "expected"), [
        ('```json\n{"ok": true}\n```', {"ok": True}),
        ('分析结果如下：\n{"text": "brace } in string", "items": [1]}\n结束',
         {"text": "brace } in string", "items": [1]}),
        ('{"ok": true, "items": [1, 2,],}', {"ok": True, "items": [1, 2]}),
        ('{"text": "keep ,} and ,]",}', {"text": "keep ,} and ,]"}),
        ({"already": "parsed"}, {"already": "parsed"}),
    ])
    def test_parser_repairs_common_structured_output(self, raw, expected):
        assert StructuredOutputParser.parse(raw) == expected

    def test_parser_rejects_unrecoverable_output(self):
        with pytest.raises(StructuredOutputError, match="Invalid structured JSON"):
            StructuredOutputParser.parse("not json at all")

    def test_chat_json_repairs_invalid_json_with_second_mock_response(self):
        client = _demo_client()
        responses = iter(["not json", '{"value": 42}'])
        prompts = []

        def chat(system_prompt, user_prompt, temperature):
            prompts.append((system_prompt, user_prompt, temperature))
            return next(responses)

        client.chat = chat

        assert client.chat_json("system", "user", repair_attempts=1) == {"value": 42}
        assert len(prompts) == 2
        assert "JSON 格式修复器" in prompts[1][0]
        assert "Invalid structured JSON" in prompts[1][1]

    def test_chat_json_repairs_schema_validation_failure(self):
        class Payload(BaseModel):
            count: int

        client = _demo_client()
        responses = iter(['{"count": "bad"}', '{"count": 3}'])
        client.chat = lambda *args, **kwargs: next(responses)

        result = client.chat_json(
            "system",
            "user",
            validator=lambda value: Payload.model_validate(value).model_dump(),
            repair_attempts=1,
        )

        assert result == {"count": 3}

    def test_chat_json_raises_after_repair_attempts_exhausted(self):
        client = _demo_client()
        client.chat = lambda *args, **kwargs: "still invalid"

        with pytest.raises(StructuredOutputError, match="repair failed"):
            client.chat_json("system", "user", repair_attempts=1)


class TestEnvironmentConfiguration:
    def test_create_client_reads_reliability_environment(self, monkeypatch):
        captured = {}

        class FakeClient:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr("main.LLMClient", FakeClient)
        monkeypatch.setenv("LLM_REQUEST_TIMEOUT", "15")
        monkeypatch.setenv("LLM_MAX_RETRIES", "4")
        monkeypatch.setenv("LLM_RETRY_BASE_DELAY", "0.25")
        monkeypatch.setenv("LLM_RETRY_MAX_DELAY", "5")
        monkeypatch.setenv("LLM_MIN_REQUEST_INTERVAL", "1.5")

        create_llm_client("openai", api_key="key")

        assert captured == {
            "provider": "openai",
            "api_key": "key",
            "request_timeout": 15.0,
            "max_retries": 4,
            "retry_base_delay": 0.25,
            "retry_max_delay": 5.0,
            "min_request_interval": 1.5,
        }
