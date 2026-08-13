"""
AI Test Tool - CLI 入口
基于大模型的智能测试辅助工具

用法:
    python main.py generate --input api_doc.json --demo
    python main.py generate-data --input api_doc.json --demo
    python main.py analyze --input error_log.txt --demo
"""

import json
import os
import sys
import click
from rich.console import Console
from rich.panel import Panel

from core.llm_client import LLMClient
from core.test_generator import TestGenerator, GeneratedTestValidationError
from core.test_data_generator import TestDataGenerator
from core.defect_analyzer import DefectAnalyzer
from core.swagger_parser import SwaggerParser

console = Console()


def configure_utf8_output():
    """让 Windows/GBK 终端安全输出中文和 emoji。"""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                # 测试捕获器、IDE 或已关闭的输出流可能不支持重配置。
                pass


def create_llm_client(provider: str, api_key: str = None, demo: bool = False) -> LLMClient:
    """创建 LLM 客户端"""
    if demo:
        return LLMClient(provider="demo")
    return LLMClient(
        provider=provider,
        api_key=api_key,
        request_timeout=float(os.environ.get("LLM_REQUEST_TIMEOUT", "30")),
        max_retries=int(os.environ.get("LLM_MAX_RETRIES", "2")),
        retry_base_delay=float(os.environ.get("LLM_RETRY_BASE_DELAY", "0.5")),
        retry_max_delay=float(os.environ.get("LLM_RETRY_MAX_DELAY", "8")),
        min_request_interval=float(
            os.environ.get("LLM_MIN_REQUEST_INTERVAL", "0")
        ),
    )


def load_input(input_path: str) -> str:
    """加载输入文件"""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with open(input_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 如果是 JSON 文件，尝试解析为 Swagger 格式
    if input_path.endswith(".json"):
        try:
            data = json.loads(content)
            if "paths" in data:
                # 标准 Swagger 格式
                return SwaggerParser.parse_dict(data)
            elif "endpoints" in data:
                # 简化的 API 列表格式
                return SwaggerParser.parse_simple_api_list(data["endpoints"])
            else:
                return content
        except json.JSONDecodeError:
            return content

    return content


def extract_base_url(input_path: str) -> str:
    """从 JSON API 文档中提取可执行测试使用的 Base URL。"""
    if not input_path.lower().endswith(".json"):
        return ""

    try:
        with open(input_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return ""

    # 项目简化格式，或将完整地址直接放在 Swagger basePath 中的格式。
    explicit_url = data.get("baseUrl") or data.get("base_url")
    base_path = data.get("basePath", "")
    if explicit_url:
        return str(explicit_url).rstrip("/")
    if isinstance(base_path, str) and base_path.startswith(("http://", "https://")):
        return base_path.rstrip("/")

    # OpenAPI 3.x
    servers = data.get("servers") or []
    if servers and isinstance(servers[0], dict) and servers[0].get("url"):
        return str(servers[0]["url"]).rstrip("/")

    # Swagger 2.x: schemes + host + basePath
    host = data.get("host")
    if host:
        schemes = data.get("schemes") or ["https"]
        scheme = schemes[0]
        normalized_path = f"/{base_path.lstrip('/')}" if base_path else ""
        return f"{scheme}://{host}{normalized_path}".rstrip("/")

    return ""


@click.group()
def cli():
    """🤖 AI Test Tool - 基于大模型的智能测试辅助工具"""
    pass


@cli.command()
@click.option("--input", "-i", "input_file", required=True, help="API 文档路径（JSON/TXT）")
@click.option("--provider", "-p", default="openai", help="LLM 提供商 (openai/claude)")
@click.option("--api-key", "-k", default=None, help="API Key")
@click.option("--output", "-o", default="output", help="输出目录")
@click.option("--demo", is_flag=True, help="Demo 模式（无需 API Key）")
@click.option("--requirements", "-r", default=None, help="额外测试要求")
@click.option(
    "--base-url",
    default=None,
    envvar="API_BASE_URL",
    help="被测 API 的 Base URL；未指定时尝试从 JSON 文档提取",
)
@click.option(
    "--validate-code/--no-validate-code",
    default=True,
    help="生成后执行 AST、语法和危险操作检查（默认开启）",
)
@click.option(
    "--execute-validation",
    is_flag=True,
    help="在受限子进程中实际执行生成测试；可能调用有副作用的 API",
)
@click.option(
    "--max-repair-attempts",
    type=click.IntRange(0, 5),
    default=2,
    show_default=True,
    help="校验失败后调用 LLM 自动修复的最大次数",
)
@click.option(
    "--execution-timeout",
    type=click.FloatRange(1.0, 300.0),
    default=30.0,
    show_default=True,
    help="受限子进程执行超时秒数",
)
def generate(input_file, provider, api_key, output, demo, requirements, base_url,
             validate_code, execute_validation, max_repair_attempts,
             execution_timeout):
    """🧪 根据 API 文档生成测试用例"""
    console.print(Panel.fit(
        "[bold cyan]AI Test Case Generator[/bold cyan]\n"
        "从 API 文档自动生成 Pytest 测试用例",
        border_style="cyan"
    ))

    # 加载输入
    api_doc = load_input(input_file)
    console.print(f"\n📄 Loaded API doc from: {input_file}")

    resolved_base_url = (base_url or extract_base_url(input_file)).rstrip("/")
    if resolved_base_url:
        console.print(f"🔗 Base URL: {resolved_base_url}")
    else:
        console.print(
            "[yellow]⚠ Base URL 未配置；运行生成用例时需传入 "
            "pytest --base-url 或设置 API_BASE_URL[/yellow]"
        )

    if execute_validation:
        if not validate_code:
            raise click.UsageError(
                "--execute-validation 不能与 --no-validate-code 同时使用"
            )
        console.print(
            "[yellow]⚠ 已开启执行校验：生成测试可能发送 POST/PUT/PATCH/DELETE "
            "请求，请仅指向测试环境[/yellow]"
        )

    # 创建 LLM 客户端
    llm = create_llm_client(provider, api_key, demo)

    # 生成测试用例
    generator = TestGenerator(llm)
    try:
        filepath = generator.generate_and_save(
            api_doc=api_doc,
            output_dir=output,
            extra_requirements=requirements or "",
            base_url=resolved_base_url,
            validate_code=validate_code,
            execute_validation=execute_validation,
            max_repair_attempts=max_repair_attempts,
            execution_timeout=execution_timeout,
        )
    except GeneratedTestValidationError as error:
        raise click.ClickException(str(error)) from error

    console.print(f"\n[bold green]🎉 Done! Test file: {filepath}[/bold green]")


@cli.command()
@click.option("--input", "-i", "input_file", required=True, help="API 文档路径")
@click.option("--provider", "-p", default="openai", help="LLM 提供商")
@click.option("--api-key", "-k", default=None, help="API Key")
@click.option("--output", "-o", default="output", help="输出目录")
@click.option("--demo", is_flag=True, help="Demo 模式")
@click.option("--fields", "-f", default=None, help="重点关注字段（逗号分隔）")
def generate_data(input_file, provider, api_key, output, demo, fields):
    """📊 根据 API 文档生成测试数据集"""
    console.print(Panel.fit(
        "[bold cyan]AI Test Data Generator[/bold cyan]\n"
        "智能构造边界值、异常值测试数据",
        border_style="cyan"
    ))

    api_doc = load_input(input_file)
    console.print(f"\n📄 Loaded API doc from: {input_file}")

    llm = create_llm_client(provider, api_key, demo)

    field_list = fields.split(",") if fields else None

    generator = TestDataGenerator(llm)
    filepath = generator.generate_and_save(
        api_doc=api_doc,
        output_dir=output,
        fields=field_list
    )

    console.print(f"\n[bold green]🎉 Done! Data file: {filepath}[/bold green]")


@cli.command()
@click.option("--input", "-i", "input_file", required=True, help="错误日志路径")
@click.option("--provider", "-p", default="openai", help="LLM 提供商")
@click.option("--api-key", "-k", default=None, help="API Key")
@click.option("--test-code", "-t", default=None, help="失败的测试代码路径")
@click.option("--api-doc", "-a", default=None, help="相关 API 文档路径")
@click.option("--demo", is_flag=True, help="Demo 模式")
def analyze(input_file, provider, api_key, test_code, api_doc, demo):
    """🔍 分析测试失败日志，定位根因"""
    console.print(Panel.fit(
        "[bold cyan]AI Defect Analyzer[/bold cyan]\n"
        "分析错误日志，定位根因并给出修复建议",
        border_style="cyan"
    ))

    # 加载错误日志
    with open(input_file, "r", encoding="utf-8") as f:
        error_log = f.read()

    # 加载测试代码（可选）
    test_code_content = ""
    if test_code and os.path.exists(test_code):
        with open(test_code, "r", encoding="utf-8") as f:
            test_code_content = f.read()

    # 加载 API 文档（可选）
    api_doc_content = ""
    if api_doc:
        api_doc_content = load_input(api_doc)

    llm = create_llm_client(provider, api_key, demo)

    analyzer = DefectAnalyzer(llm)
    result = analyzer.analyze(
        error_log=error_log,
        test_code=test_code_content,
        api_doc=api_doc_content
    )

    # 保存分析结果
    output_path = os.path.join("output", "defect_analysis.json")
    os.makedirs("output", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    console.print(f"\n[green]✅ Analysis saved: {output_path}[/green]")


@cli.command()
@click.option("--input", "-i", "input_file", required=True, help="Pytest 输出日志路径")
@click.option("--provider", "-p", default="openai", help="LLM 提供商")
@click.option("--api-key", "-k", default=None, help="API Key")
@click.option("--demo", is_flag=True, help="Demo 模式")
def analyze_pytest(input_file, provider, api_key, demo):
    """📋 分析 Pytest 完整输出，批量定位失败用例"""
    console.print(Panel.fit(
        "[bold cyan]AI Pytest Output Analyzer[/bold cyan]\n"
        "批量分析 pytest 输出中的失败用例",
        border_style="cyan"
    ))

    with open(input_file, "r", encoding="utf-8") as f:
        pytest_output = f.read()

    llm = create_llm_client(provider, api_key, demo)

    analyzer = DefectAnalyzer(llm)
    result = analyzer.analyze_pytest_output(pytest_output)

    output_path = os.path.join("output", "pytest_analysis.json")
    os.makedirs("output", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    console.print(f"\n[green]✅ Analysis saved: {output_path}[/green]")


if __name__ == "__main__":
    configure_utf8_output()
    cli()
