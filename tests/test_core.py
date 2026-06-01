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
            output_dir=str(tmp_path)
        )
        assert filepath.endswith(".py")
        # 验证文件内容
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        assert "def test_" in content
        assert "import pytest" in content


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
