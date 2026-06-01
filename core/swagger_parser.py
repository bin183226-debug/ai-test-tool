"""
Swagger/OpenAPI 文档解析器
将 Swagger JSON 解析为 LLM 可理解的 API 文档格式
"""

import json
from typing import Optional
from rich.console import Console

console = Console()


class SwaggerParser:
    """Swagger/OpenAPI 文档解析器"""

    @staticmethod
    def parse_file(filepath: str) -> str:
        """
        解析 Swagger JSON 文件

        Args:
            filepath: Swagger JSON 文件路径

        Returns:
            格式化后的 API 文档文本
        """
        with open(filepath, "r", encoding="utf-8") as f:
            swagger = json.load(f)
        return SwaggerParser.parse_dict(swagger)

    @staticmethod
    def parse_dict(swagger: dict) -> str:
        """
        解析 Swagger 字典

        Args:
            swagger: Swagger/OpenAPI 字典

        Returns:
            格式化后的 API 文档文本
        """
        lines = []

        # 基本信息
        info = swagger.get("info", {})
        lines.append(f"# API: {info.get('title', 'Unknown')}")
        lines.append(f"Version: {info.get('version', 'N/A')}")
        lines.append(f"Base URL: {swagger.get('basePath', swagger.get('servers', [{}])[0].get('url', 'N/A'))}")
        lines.append("")

        # 解析每个 endpoint
        paths = swagger.get("paths", {})
        for path, methods in paths.items():
            for method, details in methods.items():
                if method.upper() in ["GET", "POST", "PUT", "PATCH", "DELETE"]:
                    lines.append(f"## {method.upper()} {path}")
                    lines.append(f"Summary: {details.get('summary', 'N/A')}")
                    lines.append(f"Description: {details.get('description', 'N/A')}")

                    # 参数
                    parameters = details.get("parameters", [])
                    if parameters:
                        lines.append("\nParameters:")
                        for param in parameters:
                            required = "必填" if param.get("required", False) else "可选"
                            lines.append(
                                f"  - {param.get('name', '?')} "
                                f"({param.get('in', '?')}, {required}): "
                                f"{param.get('description', 'N/A')} "
                                f"[type: {param.get('type', param.get('schema', {}).get('type', '?'))}]"
                            )

                    # 响应
                    responses = details.get("responses", {})
                    if responses:
                        lines.append("\nResponses:")
                        for code, resp in responses.items():
                            lines.append(f"  - {code}: {resp.get('description', 'N/A')}")

                    lines.append("")

        return "\n".join(lines)

    @staticmethod
    def parse_simple_api_list(apis: list) -> str:
        """
        解析简化的 API 列表（非标准 Swagger 格式）

        Args:
            apis: API 列表，每个元素为 dict，包含 method, path, description 等

        Returns:
            格式化后的 API 文档文本
        """
        lines = ["# API Documentation", ""]

        for api in apis:
            lines.append(f"## {api.get('method', 'GET').upper()} {api.get('path', '/')}")
            lines.append(f"Description: {api.get('description', 'N/A')}")

            if api.get("parameters"):
                lines.append("\nParameters:")
                for param in api["parameters"]:
                    lines.append(
                        f"  - {param.get('name', '?')}: {param.get('description', 'N/A')} "
                        f"[type: {param.get('type', 'string')}, required: {param.get('required', False)}]"
                    )

            if api.get("response_example"):
                lines.append(f"\nResponse Example: {json.dumps(api['response_example'], ensure_ascii=False)}")

            lines.append("")

        return "\n".join(lines)
