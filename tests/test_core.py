"""
AI Test Tool - 单元测试
验证核心模块的基本功能
"""

import json
import pytest
from core.llm_client import LLMClient
from core.test_generator import TestGenerator
from core.test_data_generator import TestDataGenerator
from core.defect_analyzer import DefectAnalyzer
from core.swagger_parser import SwaggerParser
from main import extract_base_url


# ============================================================
#  LLM Client 测试
# ============================================================

class TestLLMClient:
    """LLM 客户端测试"""

    def test_demo_mode_init(self):
        """Demo 模式初始化"""
        client = LLMClient(provider="demo")
        assert client.provider == "demo"

    def test_demo_chat_returns_string(self):
        """Demo 模式返回字符串"""
        client = LLMClient(provider="demo")
        result = client.chat("system", "请生成测试用例")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_demo_chat_test_case(self):
        """Demo 模式返回测试用例 JSON"""
        client = LLMClient(provider="demo")
        result = client.chat("system", "请根据API文档生成测试用例")
        data = json.loads(result)
        assert "test_cases" in data
        assert len(data["test_cases"]) > 0

    def test_demo_chat_test_data(self):
        """Demo 模式返回测试数据"""
        client = LLMClient(provider="demo")
        result = client.chat("system", "请生成测试数据")
        data = json.loads(result)
        assert "test_data_sets" in data

    def test_demo_chat_defect_analysis(self):
        """Demo 模式返回缺陷分析"""
        client = LLMClient(provider="demo")
        result = client.chat("system", "请分析这个错误日志中的失败原因")
        data = json.loads(result)
        assert "defect_analysis" in data

    def test_invalid_provider(self):
        """无效的 provider 抛出异常"""
        with pytest.raises(ValueError, match="Unsupported provider"):
            LLMClient(provider="invalid")


# ============================================================
#  Test Generator 测试
# ============================================================

class TestTestGenerator:
    """测试用例生成器测试"""

    def test_generate_returns_dict(self):
        """生成结果为字典类型"""
        llm = LLMClient(provider="demo")
        gen = TestGenerator(llm)
        result = gen.generate("GET /users - 获取用户列表")
        assert isinstance(result, dict)

    def test_generate_has_test_cases(self):
        """生成结果包含 test_cases"""
        llm = LLMClient(provider="demo")
        gen = TestGenerator(llm)
        result = gen.generate("GET /users - 获取用户列表")
        assert "test_cases" in result
        assert len(result["test_cases"]) > 0

    def test_generate_test_case_structure(self):
        """每个测试用例包含必要字段"""
        llm = LLMClient(provider="demo")
        gen = TestGenerator(llm)
        result = gen.generate("GET /users")
        required_fields = ["id", "name", "method", "endpoint", "test_code"]
        for tc in result["test_cases"]:
            for field in required_fields:
                assert field in tc, f"Missing field '{field}' in test case"

    def test_generate_and_save(self, tmp_path):
        """生成并保存测试文件"""
        llm = LLMClient(provider="demo")
        gen = TestGenerator(llm)
        filepath = gen.generate_and_save(
            api_doc="GET /users - 获取用户列表",
            output_dir=str(tmp_path),
            base_url="https://api.example.com/v1/",
        )
        assert filepath.endswith(".py")
        # 验证文件内容
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        assert "def test_" in content
        assert "import pytest" in content

        conftest_path = tmp_path / "conftest.py"
        assert conftest_path.exists()
        conftest_content = conftest_path.read_text(encoding="utf-8")
        assert "def api(request):" in conftest_content
        assert "https://api.example.com/v1" in conftest_content

    def test_generated_api_client_joins_relative_url(self):
        """生成的 APIClient 能拼接相对路径并设置默认超时。"""
        namespace = {}
        exec(TestGenerator._build_conftest("https://api.example.com/v1/"), namespace)

        calls = []

        class FakeSession:
            def request(self, **kwargs):
                calls.append(kwargs)
                return "response"

            def close(self):
                pass

        client = namespace["APIClient"]("https://api.example.com/v1/", timeout=3.5)
        client.session = FakeSession()

        result = client.get("/users", params={"page": 1})

        assert result == "response"
        assert calls == [{
            "method": "GET",
            "url": "https://api.example.com/v1/users",
            "params": {"page": 1},
            "timeout": 3.5,
        }]

    def test_generated_api_client_preserves_absolute_url(self):
        """完整 URL 不应再次拼接 Base URL。"""
        namespace = {}
        exec(TestGenerator._build_conftest("https://api.example.com"), namespace)
        client = namespace["APIClient"]("https://api.example.com")

        calls = []
        client.session.request = lambda **kwargs: calls.append(kwargs)
        client.get("https://other.example.com/health")

        assert calls[0]["url"] == "https://other.example.com/health"


# ============================================================
#  Test Data Generator 测试
# ============================================================

class TestTestDataGenerator:
    """测试数据构造器测试"""

    def test_generate_returns_dict(self):
        """生成结果为字典类型"""
        llm = LLMClient(provider="demo")
        gen = TestDataGenerator(llm)
        result = gen.generate("POST /users\n字段: name(string), email(string), id(integer)")
        assert isinstance(result, dict)

    def test_generate_has_data_sets(self):
        """生成结果包含 test_data_sets"""
        llm = LLMClient(provider="demo")
        gen = TestDataGenerator(llm)
        result = gen.generate("POST /users\n字段: name, email")
        assert "test_data_sets" in result

    def test_generate_and_save(self, tmp_path):
        """生成并保存测试数据"""
        llm = LLMClient(provider="demo")
        gen = TestDataGenerator(llm)
        filepath = gen.generate_and_save(
            api_doc="POST /users\n字段: name, email, id",
            output_dir=str(tmp_path)
        )
        assert filepath.endswith(".json")


# ============================================================
#  Defect Analyzer 测试
# ============================================================

class TestDefectAnalyzer:
    """缺陷分析器测试"""

    def test_analyze_returns_dict(self):
        """分析结果为字典类型"""
        llm = LLMClient(provider="demo")
        analyzer = DefectAnalyzer(llm)
        result = analyzer.analyze("AssertionError: assert 400 == 201")
        assert isinstance(result, dict)

    def test_analyze_has_root_cause(self):
        """分析结果包含根因"""
        llm = LLMClient(provider="demo")
        analyzer = DefectAnalyzer(llm)
        result = analyzer.analyze("AssertionError: assert 400 == 201")
        assert "defect_analysis" in result
        analysis = result["defect_analysis"]
        assert "root_cause" in analysis
        assert "fix_suggestions" in analysis

    def test_analyze_pytest_output_no_failures(self):
        """分析无失败的 pytest 输出"""
        llm = LLMClient(provider="demo")
        analyzer = DefectAnalyzer(llm)
        result = analyzer.analyze_pytest_output("67 passed in 26.76s")
        assert "defect_analysis" in result


# ============================================================
#  Swagger Parser 测试
# ============================================================

class TestSwaggerParser:
    """Swagger 解析器测试"""

    def test_parse_simple_api_list(self):
        """解析简化的 API 列表"""
        apis = [
            {
                "method": "GET",
                "path": "/users",
                "description": "获取用户列表"
            },
            {
                "method": "POST",
                "path": "/users",
                "description": "创建用户",
                "parameters": [
                    {"name": "name", "type": "string", "required": True, "description": "姓名"}
                ]
            }
        ]
        result = SwaggerParser.parse_simple_api_list(apis)
        assert "GET /users" in result
        assert "POST /users" in result
        assert "name" in result

    def test_parse_dict_swagger_format(self):
        """解析标准 Swagger 格式"""
        swagger = {
            "info": {"title": "Test API", "version": "1.0"},
            "basePath": "/api",
            "paths": {
                "/users": {
                    "get": {
                        "summary": "获取用户",
                        "description": "获取所有用户",
                        "responses": {"200": {"description": "成功"}}
                    }
                }
            }
        }
        result = SwaggerParser.parse_dict(swagger)
        assert "GET /users" in result
        assert "Test API" in result


# ============================================================
#  Base URL 配置测试
# ============================================================

class TestBaseUrlConfig:
    """从不同 API 文档格式提取 Base URL。"""

    def test_extract_explicit_base_path_url(self, tmp_path):
        api_doc = tmp_path / "api.json"
        api_doc.write_text(json.dumps({
            "basePath": "https://api.example.com/v1/",
            "endpoints": [],
        }), encoding="utf-8")

        assert extract_base_url(str(api_doc)) == "https://api.example.com/v1"

    def test_extract_openapi_server(self, tmp_path):
        api_doc = tmp_path / "openapi.json"
        api_doc.write_text(json.dumps({
            "openapi": "3.0.0",
            "servers": [{"url": "https://staging.example.com/api/"}],
            "paths": {},
        }), encoding="utf-8")

        assert extract_base_url(str(api_doc)) == "https://staging.example.com/api"

    def test_extract_swagger_host_and_base_path(self, tmp_path):
        api_doc = tmp_path / "swagger.json"
        api_doc.write_text(json.dumps({
            "swagger": "2.0",
            "schemes": ["http"],
            "host": "localhost:8080",
            "basePath": "/v2",
            "paths": {},
        }), encoding="utf-8")

        assert extract_base_url(str(api_doc)) == "http://localhost:8080/v2"


# ============================================================
#  Pydantic Schema 校验测试
# ============================================================

class TestPydanticSchemas:
    """Pydantic 数据模型校验测试"""

    def test_valid_test_cases_result(self):
        """合法的测试用例数据通过校验"""
        from core.schemas import TestCasesResult
        data = {
            "test_cases": [
                {
                    "id": "TC-001",
                    "name": "测试用例",
                    "priority": "P0",
                    "method": "GET",
                    "endpoint": "/users",
                    "expected_status": 200,
                    "test_code": "def test_xxx(): pass"
                }
            ],
            "summary": {"total": 1}
        }
        result = TestCasesResult.model_validate(data)
        assert len(result.test_cases) == 1
        assert result.test_cases[0].id == "TC-001"

    def test_invalid_test_cases_missing_required(self):
        """缺少必填字段时 Pydantic 报错"""
        from core.schemas import TestCasesResult
        from pydantic import ValidationError
        data = {
            "test_cases": [
                {"name": "缺少id和method"}  # 缺少 id, method, endpoint 等必填字段
            ],
            "summary": {"total": 1}
        }
        with pytest.raises(ValidationError):
            TestCasesResult.model_validate(data)

    def test_valid_test_data_result(self):
        """合法的测试数据通过校验"""
        from core.schemas import TestDataResult
        data = {
            "test_data_sets": {
                "name": {
                    "valid": ["张三"],
                    "boundary": [""],
                    "invalid": [None]
                }
            },
            "data_combinations": [
                {"name": "张三", "scenario": "happy_path"}
            ]
        }
        result = TestDataResult.model_validate(data)
        assert "name" in result.test_data_sets
        assert result.test_data_sets["name"].valid == ["张三"]

    def test_valid_defect_analysis_result(self):
        """合法的缺陷分析数据通过校验"""
        from core.schemas import DefectAnalysisResult
        data = {
            "defect_analysis": {
                "root_cause": "缺少必填字段",
                "fix_suggestions": ["添加字段"]
            }
        }
        result = DefectAnalysisResult.model_validate(data)
        assert result.defect_analysis.root_cause == "缺少必填字段"

    def test_invalid_defect_analysis_missing_root_cause(self):
        """缺少 root_cause 时 Pydantic 报错"""
        from core.schemas import DefectAnalysisResult
        from pydantic import ValidationError
        data = {
            "defect_analysis": {
                "error_type": "AssertionError"
                # 缺少必填的 root_cause
            }
        }
        with pytest.raises(ValidationError):
            DefectAnalysisResult.model_validate(data)
