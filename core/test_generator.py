"""
测试用例生成器 - 核心模块
调用 LLM 根据 API 文档自动生成 Pytest 测试用例
"""

import json
import os
import re
from datetime import datetime
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.llm_client import LLMClient
from core.schemas import TestCasesResult
from prompts.test_case_prompt import SYSTEM_PROMPT, build_test_case_prompt

console = Console()


class TestGenerator:
    """AI 驱动的测试用例生成器"""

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
        raw_response = self.llm.chat(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.3  # 低温度，保证输出稳定性
        )

        # Step 3: 解析结果
        console.print("[3/3] Parsing response...")
        result = self._parse_response(raw_response)

        # 展示结果摘要
        self._display_summary(result)

        return result

    def generate_and_save(self, api_doc: str, output_dir: str = "output",
                          extra_requirements: str = "") -> str:
        """
        生成测试用例并保存为可执行的 Pytest 文件

        Args:
            api_doc: API 文档内容
            output_dir: 输出目录
            extra_requirements: 额外要求

        Returns:
            生成的文件路径
        """
        result = self.generate(api_doc, extra_requirements)

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok=True)

        # 生成 Pytest 文件
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"test_generated_{timestamp}.py"
        filepath = os.path.join(output_dir, filename)

        test_code = self._build_pytest_file(result)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(test_code)

        # 同时保存原始 JSON 结果
        json_path = os.path.join(output_dir, f"test_cases_{timestamp}.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        console.print(f"\n[green]✅ Test file saved: {filepath}[/green]")
        console.print(f"[green]✅ JSON result saved: {json_path}[/green]")

        return filepath

    @staticmethod
    def _parse_response(raw_response: str) -> dict:
        """
        解析 LLM 返回的 JSON 响应，并通过 Pydantic 校验结构
        """
        try:
            raw_dict = json.loads(raw_response)
        except json.JSONDecodeError:
            json_match = re.search(r'\{[\s\S]*\}', raw_response)
            if json_match:
                raw_dict = json.loads(json_match.group())
            else:
                raise ValueError(f"Failed to parse LLM response as JSON:\n{raw_response[:500]}")

        # Pydantic 校验：确保输出结构符合预期
        validated = TestCasesResult.model_validate(raw_dict)
        return validated.model_dump()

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
            'import requests',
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
