"""
缺陷分析器 - 核心模块
调用 LLM 分析测试失败日志，定位根因并给出修复建议
"""

import json
import os
from datetime import datetime
from typing import Optional
from rich.console import Console
from rich.panel import Panel

from core.llm_client import LLMClient
from core.schemas import DefectAnalysisResult
from core.structured_output import StructuredOutputParser
from prompts.defect_prompt import SYSTEM_PROMPT, build_defect_prompt

console = Console()


class DefectAnalyzer:
    """AI 驱动的缺陷分析器"""

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def analyze(self, error_log: str, test_code: str = "",
                api_doc: str = "") -> dict:
        """
        分析测试失败日志

        Args:
            error_log: 测试失败的错误日志
            test_code: 失败的测试代码
            api_doc: 相关 API 文档

        Returns:
            缺陷分析结果字典
        """
        console.print("\n[bold cyan]🔍 AI Defect Analyzer[/bold cyan]")
        console.print("=" * 50)

        # 构建 Prompt
        console.print("[1/3] Building prompt...")
        user_prompt = build_defect_prompt(error_log, test_code, api_doc)

        # 调用 LLM
        console.print(f"[2/3] Calling {self.llm.provider} LLM...")
        if hasattr(self.llm, "chat_json"):
            result = self.llm.chat_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.2,
                validator=self._validate_parsed_result,
                repair_attempts=1,
            )
        else:
            raw_response = self.llm.chat(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.2,
            )
            result = self._parse_response(raw_response)

        console.print("[3/3] Structured output validated...")

        # 展示分析结果
        self._display_analysis(result)

        return result

    def analyze_pytest_output(self, pytest_output: str) -> dict:
        """
        分析 Pytest 完整输出（自动提取 FAILED 用例）

        Args:
            pytest_output: pytest 命令的完整输出

        Returns:
            分析结果列表
        """
        import re

        # 提取失败的测试用例
        failed_pattern = r'FAILED (.*?)(?:\s|$)'
        short_traceback_pattern = r'(E\s+.*?)(?=\n\n|\Z)'

        failed_tests = re.findall(failed_pattern, pytest_output)
        errors = re.findall(short_traceback_pattern, pytest_output, re.MULTILINE)

        if not failed_tests:
            console.print("[green]✅ No failed tests found![/green]")
            return {"defect_analysis": {"error_type": "None", "message": "All tests passed"}}

        console.print(f"[yellow]Found {len(failed_tests)} failed test(s)[/yellow]")

        results = []
        for test_name, error in zip(failed_tests, errors):
            console.print(f"\n[bold]Analyzing: {test_name}[/bold]")
            result = self.analyze(error_log=error)
            results.append(result)

        return {"analyses": results, "total_failed": len(failed_tests)}

    @staticmethod
    def _parse_response(raw_response: str) -> dict:
        """解析 LLM 返回的 JSON，并通过 Pydantic 校验结构"""
        return DefectAnalyzer._validate_parsed_result(
            StructuredOutputParser.parse(raw_response)
        )

    @staticmethod
    def _validate_parsed_result(raw_dict: dict) -> dict:
        validated = DefectAnalysisResult.model_validate(raw_dict)
        return validated.model_dump()

    @staticmethod
    def _display_analysis(result: dict):
        """展示缺陷分析结果"""
        analysis = result.get("defect_analysis", result)

        # 根因分析
        root_cause = analysis.get("root_cause", "N/A")
        console.print(Panel(
            root_cause,
            title="🎯 Root Cause",
            border_style="red"
        ))

        # 影响评估
        impact = analysis.get("impact", "N/A")
        console.print(Panel(
            impact,
            title="⚡ Impact",
            border_style="yellow"
        ))

        # 修复建议
        suggestions = analysis.get("fix_suggestions", [])
        if suggestions:
            console.print("\n[bold green]💡 Fix Suggestions:[/bold green]")
            for i, suggestion in enumerate(suggestions, 1):
                console.print(f"  {i}. {suggestion}")

        # 预防措施
        prevention = analysis.get("prevention", "")
        if prevention:
            console.print(Panel(
                prevention,
                title="🛡️ Prevention",
                border_style="blue"
            ))
