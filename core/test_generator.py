"""
测试用例生成器 - 核心模块
调用 LLM 根据 API 文档自动生成 Pytest 测试用例
"""

import json
import os
from collections import Counter
from datetime import datetime
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.llm_client import LLMClient
from core.code_validator import GeneratedTestValidator
from core.schemas import TestCasesResult
from core.structured_output import StructuredOutputParser
from prompts.test_case_prompt import SYSTEM_PROMPT, build_test_case_prompt
from prompts.repair_prompt import (
    SYSTEM_PROMPT as REPAIR_SYSTEM_PROMPT,
    build_repair_prompt,
)

console = Console()


class GeneratedTestValidationError(RuntimeError):
    """生成测试经过全部修复尝试后仍未通过校验。"""

    def __init__(self, report: dict):
        self.report = report
        latest = report.get("history", [{}])[-1]
        super().__init__(
            "生成测试未通过校验，且自动修复次数已用尽："
            f"{json.dumps(latest, ensure_ascii=False)}"
        )


class TestGenerator:
    """AI 驱动的测试用例生成器"""

    __test__ = False

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def generate(self, api_doc: str, extra_requirements: str = "") -> dict:
        """
        根据 API 文档生成测试用例

        Args:
            api_doc: API 文档内容
            extra_requirements: 额外的测试要求

        Returns:
            包含 test_cases 和 summary 的字典
        """
        console.print("\n[bold cyan]🤖 AI Test Case Generator[/bold cyan]")
        console.print("=" * 50)

        # Step 1: 构建 Prompt
        console.print("[1/3] Building prompt...")
        user_prompt = build_test_case_prompt(api_doc, extra_requirements)

        # Step 2: 调用 LLM
        console.print(f"[2/3] Calling {self.llm.provider} LLM...")
        if hasattr(self.llm, "chat_json"):
            result = self.llm.chat_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.3,
                validator=self._validate_parsed_result,
                repair_attempts=1,
            )
        else:
            # 兼容测试桩和自定义旧客户端。
            raw_response = self.llm.chat(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.3,
            )
            result = self._parse_response(raw_response)

        console.print("[3/3] Structured output validated...")

        # 展示结果摘要
        self._display_summary(result)

        return result

    def generate_and_save(self, api_doc: str, output_dir: str = "output",
                          extra_requirements: str = "", base_url: str = "",
                          validate_code: bool = True,
                          execute_validation: bool = False,
                          max_repair_attempts: int = 2,
                          execution_timeout: float = 30.0) -> str:
        """
        生成测试用例并保存为可执行的 Pytest 文件

        Args:
            api_doc: API 文档内容
            output_dir: 输出目录
            extra_requirements: 额外要求
            base_url: 被测 API 的基础地址，将写入生成的 conftest.py
            validate_code: 是否执行 AST/语法检查
            execute_validation: 是否在受限子进程中实际运行生成测试
            max_repair_attempts: 校验失败后最多调用 LLM 修复的次数
            execution_timeout: 子进程执行超时秒数

        Returns:
            生成的文件路径
        """
        result = self.generate(api_doc, extra_requirements)

        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        if execute_validation and not base_url:
            raise ValueError(
                "execute_validation 需要 Base URL，请使用 --base-url "
                "或在 API 文档中配置地址"
            )

        if validate_code:
            try:
                result, validation_report = self._validate_and_repair(
                    result=result,
                    api_doc=api_doc,
                    base_url=base_url,
                    execute_validation=execute_validation,
                    max_repair_attempts=max_repair_attempts,
                    execution_timeout=execution_timeout,
                )
            except GeneratedTestValidationError as error:
                failed_report_path = os.path.join(
                    output_dir, f"validation_report_failed_{timestamp}.json"
                )
                with open(failed_report_path, "w", encoding="utf-8") as f:
                    json.dump(error.report, f, ensure_ascii=False, indent=2)
                console.print(
                    f"[red]❌ Failed validation report saved: "
                    f"{failed_report_path}[/red]"
                )
                raise
        else:
            validation_report = {
                "passed": True,
                "validation_enabled": False,
                "execution_enabled": False,
                "repair_attempts_used": 0,
                "history": [],
            }

        # 生成 Pytest 文件
        filename = f"test_generated_{timestamp}.py"
        filepath = os.path.join(output_dir, filename)

        test_code = self._build_pytest_file(result)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(test_code)

        # 同时保存原始 JSON 结果
        json_path = os.path.join(output_dir, f"test_cases_{timestamp}.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        report_path = os.path.join(output_dir, f"validation_report_{timestamp}.json")
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(validation_report, f, ensure_ascii=False, indent=2)

        # 生成可直接执行测试所需的 requests 客户端和 api fixture。
        conftest_path = os.path.join(output_dir, "conftest.py")
        with open(conftest_path, "w", encoding="utf-8") as f:
            f.write(self._build_conftest(base_url))

        console.print(f"\n[green]✅ Test file saved: {filepath}[/green]")
        console.print(f"[green]✅ JSON result saved: {json_path}[/green]")
        console.print(f"[green]✅ Pytest fixture saved: {conftest_path}[/green]")
        console.print(f"[green]✅ Validation report saved: {report_path}[/green]")

        return filepath

    def _validate_and_repair(self, result: dict, api_doc: str, base_url: str,
                             execute_validation: bool,
                             max_repair_attempts: int,
                             execution_timeout: float):
        """执行静态/动态校验，并把失败反馈给 LLM 自动修复。"""
        validator = GeneratedTestValidator()
        current_result = result
        history = []
        max_repair_attempts = max(0, max_repair_attempts)

        for attempt in range(max_repair_attempts + 1):
            console.print(
                f"[bold cyan]🔎 Validation attempt "
                f"{attempt + 1}/{max_repair_attempts + 1}[/bold cyan]"
            )
            static_result = validator.validate_test_cases(current_result)
            attempt_result = {
                "attempt": attempt + 1,
                "static_validation": static_result,
                "execution": {"skipped": not execute_validation},
            }

            passed = static_result["passed"]
            if passed and execute_validation:
                execution_result = validator.execute_pytest(
                    pytest_code=self._build_pytest_file(current_result),
                    conftest_code=self._build_conftest(base_url),
                    timeout_seconds=execution_timeout,
                )
                attempt_result["execution"] = execution_result
                passed = execution_result["passed"]

            attempt_result["passed"] = passed
            history.append(attempt_result)

            if passed:
                console.print("[green]✅ Generated tests passed validation[/green]")
                return current_result, {
                    "passed": True,
                    "validation_enabled": True,
                    "execution_enabled": execute_validation,
                    "repair_attempts_used": attempt,
                    "history": history,
                    "sandbox_note": (
                        "受限子进程提供临时目录、最小环境和超时，"
                        "但不是操作系统级安全边界"
                    ),
                }

            if attempt >= max_repair_attempts:
                report = {
                    "passed": False,
                    "validation_enabled": True,
                    "execution_enabled": execute_validation,
                    "repair_attempts_used": attempt,
                    "history": history,
                }
                raise GeneratedTestValidationError(report)

            console.print(
                f"[yellow]🛠 Validation failed; asking {self.llm.provider} "
                "to repair generated tests...[/yellow]"
            )
            repair_response = self.llm.chat(
                system_prompt=REPAIR_SYSTEM_PROMPT,
                user_prompt=build_repair_prompt(
                    api_doc=api_doc,
                    current_result=current_result,
                    validation_feedback=attempt_result,
                ),
                temperature=0.1,
            )
            try:
                current_result = self._parse_response(repair_response)
            except Exception as error:
                attempt_result["repair_response_error"] = {
                    "type": type(error).__name__,
                    "message": str(error),
                }
                # 当前结果保持不变，下一轮会携带本次解析错误继续修复。
                continue

        raise AssertionError("unreachable")

    @staticmethod
    def _parse_response(raw_response: str) -> dict:
        """
        解析 LLM 返回的 JSON 响应，并通过 Pydantic 校验结构
        """
        return TestGenerator._validate_parsed_result(
            StructuredOutputParser.parse(raw_response)
        )

    @staticmethod
    def _validate_parsed_result(raw_dict: dict) -> dict:
        """执行测试用例 Schema 校验并规范化统计。"""
        validated = TestCasesResult.model_validate(raw_dict)
        result = validated.model_dump()
        return TestGenerator._normalize_summary(result)

    @staticmethod
    def _normalize_summary(result: dict) -> dict:
        """根据实际测试用例重算汇总，避免采信 LLM 的不一致统计。"""
        test_cases = result.get("test_cases", [])
        priority_counts = Counter(
            str(test_case.get("priority", "UNKNOWN")).upper()
            for test_case in test_cases
        )
        method_counts = Counter(
            str(test_case.get("method", "UNKNOWN")).upper()
            for test_case in test_cases
        )

        # 保留固定优先级的零值，便于不同生成结果之间直接比较。
        by_priority = {
            priority: priority_counts.pop(priority, 0)
            for priority in ("P0", "P1", "P2")
        }
        by_priority.update(dict(sorted(priority_counts.items())))

        summary = result.setdefault("summary", {})
        summary["total"] = len(test_cases)
        summary["by_priority"] = by_priority
        summary["by_method"] = dict(sorted(method_counts.items()))
        return result

    @staticmethod
    def _display_summary(result: dict):
        """在终端展示生成结果摘要"""
        test_cases = result.get("test_cases", [])
        summary = result.get("summary", {})

        table = Table(title="📋 Generated Test Cases Summary")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="white")
        table.add_column("Method", style="green")
        table.add_column("Endpoint", style="yellow")
        table.add_column("Priority", style="bold")

        for tc in test_cases:
            priority_color = {"P0": "red", "P1": "yellow", "P2": "white"}.get(tc.get("priority", ""), "white")
            table.add_row(
                tc.get("id", ""),
                tc.get("name", ""),
                tc.get("method", ""),
                tc.get("endpoint", ""),
                f"[{priority_color}]{tc.get('priority', '')}[/{priority_color}]"
            )

        console.print(table)
        console.print(f"\n[bold]Total: {summary.get('total', len(test_cases))} test cases[/bold]")

    @staticmethod
    def _build_pytest_file(result: dict) -> str:
        """将生成的测试用例组装成完整的 Pytest 文件"""
        test_cases = result.get("test_cases", [])
        summary = result.get("summary", {})

        lines = [
            '"""',
            'AI Generated Test Cases',
            f'Generated at: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
            f'Total: {summary.get("total", len(test_cases))} test cases',
            f'Coverage: {summary.get("coverage", "N/A")}',
            '"""',
            '',
            'import pytest',
            '',
            '',
            '# ============================================================',
            '# AI Generated Test Cases',
            '# ============================================================',
            '',
        ]

        for tc in test_cases:
            # 添加注释头
            lines.append(f'# {tc.get("id", "")}: {tc.get("name", "")}')
            lines.append(f'# Priority: {tc.get("priority", "P1")} | {tc.get("description", "")}')
            lines.append('')

            # 添加测试代码
            test_code = tc.get("test_code", "")
            if test_code:
                lines.append(test_code)
            else:
                # 如果没有 test_code，根据信息生成基本结构
                lines.append(f'def test_{tc.get("id", "unknown").lower().replace("-", "_")}(api):')
                lines.append(f'    """{tc.get("description", "")}"""')
                lines.append(f'    response = api.{tc.get("method", "get").lower()}("{tc.get("endpoint", "/")}")')
                lines.append(f'    assert response.status_code == {tc.get("expected_status", 200)}')

            lines.append('')
            lines.append('')

        return '\n'.join(lines)

    @staticmethod
    def _build_conftest(base_url: str = "") -> str:
        """生成 requests API 客户端及 Pytest api fixture。"""
        normalized_base_url = (base_url or "").rstrip("/")
        return f'''"""
AI Test Tool generated Pytest fixtures.

Base URL precedence:
1. pytest --base-url
2. API_BASE_URL environment variable
3. URL detected from the input API document
"""

import os
from urllib.parse import urlsplit

import pytest
import requests


DEFAULT_BASE_URL = {normalized_base_url!r}


class APIClient:
    """A small requests client that accepts relative API paths."""

    def __init__(self, base_url, timeout=10.0):
        if not base_url:
            raise ValueError(
                "API Base URL is required. Pass pytest --base-url or set API_BASE_URL."
            )
        self.base_url = base_url.rstrip("/")
        self.base_origin = urlsplit(self.base_url)
        self.timeout = timeout
        self.session = requests.Session()

    def request(self, method, path, **kwargs):
        if path.startswith(("http://", "https://")):
            target_origin = urlsplit(path)
            if (target_origin.scheme, target_origin.netloc) != (
                self.base_origin.scheme,
                self.base_origin.netloc,
            ):
                raise ValueError("Cross-origin requests are not allowed")
            url = path
        else:
            url = f"{{self.base_url}}/{{path.lstrip('/')}}"
        kwargs.setdefault("timeout", self.timeout)
        return self.session.request(method=method, url=url, **kwargs)

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def put(self, path, **kwargs):
        return self.request("PUT", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("DELETE", path, **kwargs)

    def close(self):
        self.session.close()


def pytest_addoption(parser):
    group = parser.getgroup("ai-test-tool")
    group.addoption(
        "--base-url",
        action="store",
        default=None,
        help="Base URL of the API under test (or set API_BASE_URL)",
    )
    group.addoption(
        "--request-timeout",
        action="store",
        type=float,
        default=10.0,
        help="HTTP request timeout in seconds (default: 10)",
    )


@pytest.fixture(scope="session")
def api(request):
    base_url = (
        request.config.getoption("--base-url")
        or os.environ.get("API_BASE_URL")
        or DEFAULT_BASE_URL
    )
    if not base_url:
        pytest.fail(
            "API Base URL is required. Run pytest with --base-url URL "
            "or set API_BASE_URL."
        )

    client = APIClient(
        base_url=base_url,
        timeout=request.config.getoption("--request-timeout"),
    )
    yield client
    client.close()
'''
