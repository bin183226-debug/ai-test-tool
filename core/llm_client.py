"""
LLM 客户端 - 多 Provider 适配层
支持 OpenAI、Claude、Demo（离线）三种模式
"""

import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Optional
from rich.console import Console

from core.structured_output import StructuredOutputError, StructuredOutputParser

console = Console()


class LLMClient:
    """统一的 LLM 调用客户端"""

    def __init__(self, provider: str = "demo", api_key: Optional[str] = None,
                 model: Optional[str] = None, request_timeout: float = 30.0,
                 max_retries: int = 2, retry_base_delay: float = 0.5,
                 retry_max_delay: float = 8.0,
                 min_request_interval: float = 0.0,
                 sleep_fn: Callable[[float], None] = time.sleep,
                 time_fn: Callable[[], float] = time.monotonic,
                 random_fn: Callable[[], float] = random.random):
        """
        初始化 LLM 客户端

        Args:
            provider: 提供商，支持 "openai" / "claude" / "demo"
            api_key: API Key（Demo 模式可不传）
            model: 模型名称（不传则使用默认）
            request_timeout: 单次 SDK 请求超时秒数
            max_retries: 可重试错误的最大重试次数（不含首次请求）
            retry_base_delay: 指数退避基础秒数
            retry_max_delay: 单次退避最大秒数
            min_request_interval: 同一客户端两次请求的最小间隔
        """
        self.provider = provider.lower()
        self.api_key = api_key
        self.model = model
        if request_timeout <= 0:
            raise ValueError("request_timeout must be greater than 0")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        if retry_base_delay < 0 or retry_max_delay < 0:
            raise ValueError("retry delays cannot be negative")
        if min_request_interval < 0:
            raise ValueError("min_request_interval cannot be negative")

        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.retry_max_delay = retry_max_delay
        self.min_request_interval = min_request_interval
        self._sleep = sleep_fn
        self._time = time_fn
        self._random = random_fn
        self._last_request_at = None
        self._rate_limit_lock = threading.Lock()

        if self.provider == "openai":
            self._init_openai()
        elif self.provider == "claude":
            self._init_claude()
        elif self.provider == "demo":
            console.print("[yellow]⚡ Running in Demo mode (no LLM API required)[/yellow]")
        else:
            raise ValueError(f"Unsupported provider: {provider}. Use 'openai', 'claude', or 'demo'")

    def _init_openai(self):
        """初始化 OpenAI 客户端"""
        try:
            import openai
            self.client = openai.OpenAI(
                api_key=self.api_key or os.environ.get("OPENAI_API_KEY"),
                timeout=self.request_timeout,
                max_retries=0,
            )
            self.model = self.model or "gpt-4o"
            console.print(f"[green]✓ OpenAI client initialized (model: {self.model})[/green]")
        except ImportError:
            raise ImportError("Please install openai: pip install openai")

    def _init_claude(self):
        """初始化 Claude 客户端"""
        try:
            import anthropic
            self.client = anthropic.Anthropic(
                api_key=self.api_key or os.environ.get("ANTHROPIC_API_KEY"),
                timeout=self.request_timeout,
                max_retries=0,
            )
            self.model = self.model or "claude-sonnet-4-20250514"
            console.print(f"[green]✓ Claude client initialized (model: {self.model})[/green]")
        except ImportError:
            raise ImportError("Please install anthropic: pip install anthropic")

    def chat(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        """
        发送对话请求

        Args:
            system_prompt: 系统提示词
            user_prompt: 用户提示词
            temperature: 温度参数（越低越确定）

        Returns:
            LLM 返回的文本内容
        """
        if self.provider == "demo":
            return self._demo_response(user_prompt)
        elif self.provider == "openai":
            return self._openai_chat(system_prompt, user_prompt, temperature)
        elif self.provider == "claude":
            return self._claude_chat(system_prompt, user_prompt, temperature)

    def _openai_chat(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        """OpenAI 调用"""
        response = self._request_with_retry(
            lambda: self.client.chat.completions.create(
                model=self.model,
                temperature=temperature,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
        )
        return response.choices[0].message.content

    def _claude_chat(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        """Claude 调用"""
        response = self._request_with_retry(
            lambda: self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                temperature=temperature,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_prompt},
                ],
            )
        )
        return response.content[0].text

    def chat_json(self, system_prompt: str, user_prompt: str,
                  temperature: float = 0.3, validator=None,
                  repair_attempts: int = 1):
        """获取、解析并按需让 LLM 修复结构化 JSON 输出。"""
        if repair_attempts < 0:
            raise ValueError("repair_attempts cannot be negative")

        raw_response = self.chat(system_prompt, user_prompt, temperature)
        last_error = None

        for attempt in range(repair_attempts + 1):
            try:
                parsed = StructuredOutputParser.parse(raw_response)
                return validator(parsed) if validator else parsed
            except Exception as error:
                last_error = error
                if attempt >= repair_attempts:
                    break

                raw_response = self.chat(
                    system_prompt=(
                        "你是 JSON 格式修复器。只返回修复后的完整 JSON，"
                        "不要返回 Markdown 或解释文字。不得改变原始业务含义。"
                    ),
                    user_prompt=(
                        "以下结构化输出无法解析或未通过 Schema 校验。\n"
                        f"错误：{type(error).__name__}: {error}\n"
                        "原始输出：\n"
                        f"{str(raw_response)[:12000]}"
                    ),
                    temperature=0.0,
                )

        raise StructuredOutputError(
            "Structured output repair failed after "
            f"{repair_attempts} attempt(s): {last_error}"
        ) from last_error

    def _request_with_retry(self, request_callable):
        """统一处理超时、连接错误、429 和服务端错误。"""
        for attempt in range(self.max_retries + 1):
            self._wait_for_rate_limit()
            try:
                return request_callable()
            except Exception as error:
                if attempt >= self.max_retries or not self._is_retryable(error):
                    raise
                delay = self._retry_delay(error, attempt)
                console.print(
                    f"[yellow]LLM request failed ({type(error).__name__}); "
                    f"retrying in {delay:.2f}s "
                    f"[{attempt + 1}/{self.max_retries}][/yellow]"
                )
                self._sleep(delay)

        raise AssertionError("unreachable")

    def _wait_for_rate_limit(self):
        """客户端内的线程安全最小请求间隔限制。"""
        with self._rate_limit_lock:
            now = self._time()
            if self._last_request_at is not None:
                remaining = self.min_request_interval - (now - self._last_request_at)
                if remaining > 0:
                    self._sleep(remaining)
                    now = self._time()
            self._last_request_at = now

    @staticmethod
    def _status_code(error):
        status_code = getattr(error, "status_code", None)
        if status_code is not None:
            return status_code
        response = getattr(error, "response", None)
        return getattr(response, "status_code", None)

    @classmethod
    def _is_retryable(cls, error):
        status_code = cls._status_code(error)
        if status_code in {408, 409, 425, 429}:
            return True
        if isinstance(status_code, int) and status_code >= 500:
            return True

        error_name = type(error).__name__.lower()
        return any(keyword in error_name for keyword in (
            "timeout", "connection", "ratelimit", "temporarilyunavailable"
        ))

    def _retry_delay(self, error, attempt):
        retry_after = self._retry_after_seconds(error)
        if retry_after is not None:
            return min(max(0.0, retry_after), self.retry_max_delay)

        exponential_delay = self.retry_base_delay * (2 ** attempt)
        jitter = exponential_delay * 0.2 * self._random()
        return min(exponential_delay + jitter, self.retry_max_delay)

    @staticmethod
    def _retry_after_seconds(error):
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", None) or getattr(error, "headers", None)
        if not headers:
            return None

        value = headers.get("retry-after") or headers.get("Retry-After")
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(str(value))
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                return max(
                    0.0,
                    (retry_at - datetime.now(timezone.utc)).total_seconds(),
                )
            except (TypeError, ValueError, OverflowError):
                return None

    def _demo_response(self, user_prompt: str) -> str:
        """
        Demo 模式 - 返回预设的结构化响应
        用于演示和测试，无需调用真实 API
        """
        # 根据 prompt 内容返回对应的 demo 响应
        prompt_lower = user_prompt.lower()

        # 1. 缺陷分析（最具体的关键词，优先匹配）
        defect_keywords = ["缺陷", "根因", "错误日志", "失败原因", "失败日志",
                           "fix suggestion", "error log", "assertionerror"]
        is_defect = any(kw in user_prompt for kw in defect_keywords) or \
                    any(kw in prompt_lower for kw in defect_keywords)
        if is_defect:
            return self._demo_defect_analysis()

        # 2. 测试数据（"生成测试数据"比"生成测试"更具体，优先匹配）
        if ("测试数据" in user_prompt and "测试用例" not in user_prompt) or \
           "test data" in prompt_lower:
            return self._demo_test_data()

        # 3. 测试用例
        if "测试用例" in user_prompt or "生成测试" in user_prompt or \
           "test case" in prompt_lower or "generate" in prompt_lower:
            return self._demo_test_cases()

        # 4. 默认返回测试用例
        return self._demo_test_cases()

    @staticmethod
    def _demo_test_cases() -> str:
        """Demo: 测试用例生成结果"""
        return json.dumps({
            "test_cases": [
                {
                    "id": "TC-001",
                    "name": "获取用户列表-正常场景",
                    "description": "验证GET /users接口返回200及正确的用户列表结构",
                    "priority": "P0",
                    "method": "GET",
                    "endpoint": "/users",
                    "expected_status": 200,
                    "assertions": [
                        "响应状态码为200",
                        "响应体为列表类型",
                        "列表长度大于0",
                        "每个元素包含id、name、email字段"
                    ],
                    "test_code": '''def test_get_users_list(api):
    """TC-001: 获取用户列表-正常场景"""
    response = api.get("/users")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0
    for user in data:
        assert "id" in user
        assert "name" in user
        assert "email" in user'''
                },
                {
                    "id": "TC-002",
                    "name": "获取用户详情-有效ID",
                    "description": "验证根据有效ID获取单个用户信息",
                    "priority": "P0",
                    "method": "GET",
                    "endpoint": "/users/{id}",
                    "expected_status": 200,
                    "assertions": [
                        "响应状态码为200",
                        "返回的id与请求一致",
                        "包含name、email、phone、website字段"
                    ],
                    "test_code": '''@pytest.mark.parametrize("user_id", [1, 5, 10])
def test_get_user_by_valid_id(api, user_id):
    """TC-002: 获取用户详情-有效ID（数据驱动）"""
    response = api.get(f"/users/{user_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == user_id
    assert "name" in data
    assert "email" in data
    assert "phone" in data
    assert "website" in data'''
                },
                {
                    "id": "TC-003",
                    "name": "获取用户详情-无效ID",
                    "description": "验证不存在的ID返回404",
                    "priority": "P1",
                    "method": "GET",
                    "endpoint": "/users/{id}",
                    "expected_status": 404,
                    "assertions": [
                        "响应状态码为404"
                    ],
                    "test_code": '''def test_get_user_by_invalid_id(api):
    """TC-003: 获取用户详情-无效ID"""
    response = api.get("/users/99999")
    assert response.status_code == 404'''
                },
                {
                    "id": "TC-004",
                    "name": "创建用户-正常场景",
                    "description": "验证POST /users创建用户返回201",
                    "priority": "P0",
                    "method": "POST",
                    "endpoint": "/users",
                    "expected_status": 201,
                    "assertions": [
                        "响应状态码为201",
                        "返回体包含id字段",
                        "返回的name与请求一致"
                    ],
                    "test_code": '''def test_create_user(api):
    """TC-004: 创建用户-正常场景"""
    payload = {
        "name": "Test User",
        "username": "testuser",
        "email": "test@example.com"
    }
    response = api.post("/users", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["name"] == payload["name"]'''
                },
                {
                    "id": "TC-005",
                    "name": "创建用户-缺少必填字段",
                    "description": "验证缺少name字段时接口的错误处理",
                    "priority": "P1",
                    "method": "POST",
                    "endpoint": "/users",
                    "expected_status": 400,
                    "assertions": [
                        "响应状态码为400或422",
                        "错误信息提示缺少必填字段"
                    ],
                    "test_code": '''def test_create_user_missing_name(api):
    """TC-005: 创建用户-缺少必填字段"""
    payload = {"username": "testuser", "email": "test@example.com"}
    response = api.post("/users", json=payload)
    assert response.status_code in [400, 422]'''
                },
                {
                    "id": "TC-006",
                    "name": "更新用户信息",
                    "description": "验证PUT /users/{id}更新用户信息",
                    "priority": "P0",
                    "method": "PUT",
                    "endpoint": "/users/{id}",
                    "expected_status": 200,
                    "assertions": [
                        "响应状态码为200",
                        "返回的name为更新后的值"
                    ],
                    "test_code": '''def test_update_user(api):
    """TC-006: 更新用户信息"""
    payload = {
        "name": "Updated Name",
        "username": "testuser",
        "email": "updated@example.com"
    }
    response = api.put("/users/1", json=payload)
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Name"'''
                },
                {
                    "id": "TC-007",
                    "name": "删除用户",
                    "description": "验证DELETE /users/{id}删除用户",
                    "priority": "P1",
                    "method": "DELETE",
                    "endpoint": "/users/{id}",
                    "expected_status": 200,
                    "assertions": [
                        "响应状态码为200"
                    ],
                    "test_code": '''def test_delete_user(api):
    """TC-007: 删除用户"""
    response = api.delete("/users/1")
    assert response.status_code == 200'''
                }
            ],
            "summary": {
                "total": 7,
                "by_priority": {"P0": 3, "P1": 3, "P2": 1},
                "by_method": {"GET": 3, "POST": 2, "PUT": 1, "DELETE": 1},
                "coverage": "覆盖CRUD全流程 + 异常场景 + 边界值"
            }
        }, ensure_ascii=False, indent=2)

    @staticmethod
    def _demo_test_data() -> str:
        """Demo: 测试数据构造结果"""
        return json.dumps({
            "test_data_sets": {
                "name": {
                    "valid": ["张三", "John Doe", "A", "Maria Garcia-Lopez"],
                    "boundary": ["", " "],
                    "invalid": [None, 123, "!@#$%"]
                },
                "username": {
                    "valid": ["zhangsan", "john_doe", "admin001"],
                    "boundary": ["", "a"],
                    "invalid": [None, "!@#$", "   "]
                },
                "email": {
                    "valid": ["user@example.com", "test.name@domain.co.uk", "a@b.c"],
                    "boundary": ["user@.com", "@domain.com", "user@domain"],
                    "invalid": ["", "not-an-email", "user@", None]
                },
                "phone": {
                    "valid": ["1-770-736-8031", "+86-138-0000-1234", "021-12345678"],
                    "boundary": ["", "0"],
                    "invalid": [None, "abc-phone", "12345"]
                },
                "id": {
                    "valid": [1, 42, 999],
                    "boundary": [0, -1, 2147483647],
                    "invalid": ["abc", None, 3.14]
                }
            },
            "data_combinations": [
                {"name": "张三", "username": "zhangsan", "email": "zhang@test.com", "phone": "13800001234", "id": 1, "scenario": "happy_path"},
                {"name": "", "username": "valid_user", "email": "valid@test.com", "phone": "13800001234", "id": 1, "scenario": "empty_name"},
                {"name": "Test", "username": "valid_user", "email": "invalid-email", "phone": "13800001234", "id": 1, "scenario": "invalid_email"},
                {"name": "Test", "username": "valid_user", "email": "valid@test.com", "phone": "13800001234", "id": -1, "scenario": "negative_id"},
            ]
        }, ensure_ascii=False, indent=2)

    @staticmethod
    def _demo_defect_analysis() -> str:
        """Demo: 缺陷分析结果"""
        return json.dumps({
            "defect_analysis": {
                "error_type": "AssertionError",
                "error_message": "assert 400 == 201",
                "root_cause": "创建用户接口返回400 Bad Request，请求体缺少必填字段'email'，导致服务端拒绝创建",
                "impact": "影响用户注册流程的核心功能，属于P0级别缺陷",
                "fix_suggestions": [
                    "在测试用例的payload中添加必填字段'email'",
                    "建议在测试前置条件中校验请求体的完整性",
                    "建议增加参数校验的专项测试用例，覆盖所有必填字段缺失场景"
                ],
                "related_test_cases": [
                    "TC-004: 创建用户-正常场景",
                    "TC-005: 创建用户-缺少必填字段"
                ],
                "prevention": "在CI流水线中增加请求体schema校验，确保测试数据的有效性"
            }
        }, ensure_ascii=False, indent=2)
