"""
测试数据构造器 - 核心模块
调用 LLM 根据接口字段定义智能生成测试数据集
"""

import json
import os
from datetime import datetime
from typing import Optional, List
from rich.console import Console
from rich.table import Table

from core.llm_client import LLMClient
from core.schemas import TestDataResult
from core.structured_output import StructuredOutputParser
from prompts.test_data_prompt import SYSTEM_PROMPT, build_test_data_prompt

console = Console()


class TestDataGenerator:
    """AI 驱动的测试数据构造器"""

    __test__ = False

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    def generate(self, api_doc: str, fields: Optional[List[str]] = None) -> dict:
        """
        根据 API 文档生成测试数据集

        Args:
            api_doc: API 文档内容
            fields: 重点关注的字段列表

        Returns:
            包含 test_data_sets 和 data_combinations 的字典
        """
        console.print("\n[bold cyan]🤖 AI Test Data Generator[/bold cyan]")
        console.print("=" * 50)

        # 构建 Prompt
        console.print("[1/3] Building prompt...")
        user_prompt = build_test_data_prompt(api_doc, fields)

        # 调用 LLM
        console.print(f"[2/3] Calling {self.llm.provider} LLM...")
        if hasattr(self.llm, "chat_json"):
            result = self.llm.chat_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.4,
                validator=self._validate_parsed_result,
                repair_attempts=1,
            )
        else:
            raw_response = self.llm.chat(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                temperature=0.4,
            )
            result = self._parse_response(raw_response)

        console.print("[3/3] Structured output validated...")

        # 展示结果
        self._display_data_sets(result)

        return result

    def generate_and_save(self, api_doc: str, output_dir: str = "output",
                          fields: Optional[List[str]] = None) -> str:
        """生成测试数据并保存"""
        result = self.generate(api_doc, fields)

        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # 保存 JSON
        json_path = os.path.join(output_dir, f"test_data_{timestamp}.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        # 生成可导入的 Python 数据模块
        py_path = os.path.join(output_dir, f"test_data_{timestamp}.py")
        with open(py_path, "w", encoding="utf-8") as f:
            f.write(self._build_python_data_module(result))

        console.print(f"\n[green]✅ Data JSON saved: {json_path}[/green]")
        console.print(f"[green]✅ Data module saved: {py_path}[/green]")

        return json_path

    @staticmethod
    def _parse_response(raw_response: str) -> dict:
        """解析 LLM 返回的 JSON，并通过 Pydantic 校验结构"""
        return TestDataGenerator._validate_parsed_result(
            StructuredOutputParser.parse(raw_response)
        )

    @staticmethod
    def _validate_parsed_result(raw_dict: dict) -> dict:
        validated = TestDataResult.model_validate(raw_dict)
        return validated.model_dump()

    @staticmethod
    def _display_data_sets(result: dict):
        """展示生成的测试数据"""
        data_sets = result.get("test_data_sets", {})

        for field_name, data in data_sets.items():
            table = Table(title=f"📊 Test Data: {field_name}")
            table.add_column("Type", style="cyan", width=10)
            table.add_column("Values", style="white")

            for data_type in ["valid", "boundary", "invalid"]:
                values = data.get(data_type, [])
                type_color = {"valid": "green", "boundary": "yellow", "invalid": "red"}[data_type]
                table.add_row(
                    f"[{type_color}]{data_type}[/{type_color}]",
                    ", ".join(str(v) for v in values)
                )

            console.print(table)

        combinations = result.get("data_combinations", [])
        if combinations:
            console.print(f"\n[bold]Generated {len(combinations)} data combinations:[/bold]")
            for i, combo in enumerate(combinations, 1):
                scenario = combo.get("scenario", f"scenario_{i}")
                display_data = {
                    key: value for key, value in combo.items() if key != "scenario"
                }
                console.print(f"  {i}. [{scenario}] {display_data}")

    @staticmethod
    def _build_python_data_module(result: dict) -> str:
        """生成可导入的 Python 测试数据模块"""
        lines = [
            '"""',
            'AI Generated Test Data',
            f'Generated at: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
            '"""',
            '',
            '',
        ]

        # 生成各字段的数据集
        data_sets = result.get("test_data_sets", {})
        for field_name, data in data_sets.items():
            lines.append(f'# {field_name} - 测试数据集')
            lines.append(f'{field_name.upper()}_VALID = {json.dumps(data.get("valid", []), ensure_ascii=False)}')
            lines.append(f'{field_name.upper()}_BOUNDARY = {json.dumps(data.get("boundary", []), ensure_ascii=False)}')
            lines.append(f'{field_name.upper()}_INVALID = {json.dumps(data.get("invalid", []), ensure_ascii=False)}')
            lines.append('')

        # 生成数据组合
        combinations = result.get("data_combinations", [])
        if combinations:
            lines.append('# 数据组合（用于数据驱动测试）')
            lines.append('DATA_COMBINATIONS = [')
            for combo in combinations:
                lines.append(f'    {json.dumps(combo, ensure_ascii=False)},')
            lines.append(']')
            lines.append('')
            lines.append('')
            lines.append('# 使用示例:')
            lines.append('# @pytest.mark.parametrize("data", DATA_COMBINATIONS,')
            lines.append('#     ids=[d["scenario"] for d in DATA_COMBINATIONS])')
            lines.append('# def test_with_data(api, data):')
            lines.append('#     payload = {k: v for k, v in data.items() if k != "scenario"}')
            lines.append('#     response = api.post("/endpoint", json=payload)')
            lines.append('#     ...')

        return '\n'.join(lines)
