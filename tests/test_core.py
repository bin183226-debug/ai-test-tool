"""
AI Test Tool - 单元测试
验证核心模块的基本功能
"""

import json
from copy import deepcopy
import pytest
from core.code_validator import GeneratedTestValidator
from core.llm_client import LLMClient
from core.test_generator import TestGenerator, GeneratedTestValidationError
from core.test_data_generator import TestDataGenerator
from core.defect_analyzer import DefectAnalyzer
from core.swagger_parser import SwaggerParser
from main import configure_utf8_output, extract_base_url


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

    def test_summary_is_recalculated_from_actual_test_cases(self):
        """LLM 返回的错误汇总必须被实际用例统计覆盖。"""
        raw_result = {
            "test_cases": [
                {
                    "id": "TC-001",
                    "name": "get",
                    "priority": "P0",
                    "method": "get",
                    "endpoint": "/users",
                    "expected_status": 200,
                    "test_code": "def test_get():\n    assert True",
                },
                {
                    "id": "TC-002",
                    "name": "post",
                    "priority": "P1",
                    "method": "POST",
                    "endpoint": "/users",
                    "expected_status": 201,
                    "test_code": "def test_post():\n    assert True",
                },
                {
                    "id": "TC-003",
                    "name": "another post",
                    "priority": "P0",
                    "method": "post",
                    "endpoint": "/users",
                    "expected_status": 201,
                    "test_code": "def test_post_again():\n    assert True",
                },
            ],
            "summary": {
                "total": 99,
                "by_priority": {"P2": 99},
                "by_method": {"DELETE": 99},
                "coverage": "保留原覆盖说明",
            },
        }

        result = TestGenerator._parse_response(json.dumps(raw_result))

        assert result["summary"] == {
            "total": 3,
            "by_priority": {"P0": 2, "P1": 1, "P2": 0},
            "by_method": {"GET": 1, "POST": 2},
            "coverage": "保留原覆盖说明",
        }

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
        reports = list(tmp_path.glob("validation_report_*.json"))
        assert len(reports) == 1
        report = json.loads(reports[0].read_text(encoding="utf-8"))
        assert report["passed"] is True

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

    def test_generated_api_client_rejects_cross_origin_url(self):
        """完整 URL 不得绕过 Base URL 访问其他来源。"""
        namespace = {}
        exec(TestGenerator._build_conftest("https://api.example.com"), namespace)
        client = namespace["APIClient"]("https://api.example.com")

        with pytest.raises(ValueError, match="Cross-origin"):
            client.get("https://other.example.com/health")

    def test_auto_repair_after_syntax_failure(self, tmp_path):
        """语法失败应反馈给 LLM，并保存修复后的可执行代码。"""
        broken_result = {
            "test_cases": [{
                "id": "TC-001",
                "name": "broken",
                "priority": "P0",
                "method": "GET",
                "endpoint": "/health",
                "expected_status": 200,
                "test_code": "def test_health(:\n    pass",
            }],
            "summary": {"total": 1},
        }
        repaired_result = {
            **broken_result,
            "test_cases": [{
                **broken_result["test_cases"][0],
                "name": "repaired",
                "test_code": "def test_health():\n    assert 1 == 1",
            }],
        }

        class RepairingLLM:
            provider = "repair-test"

            def __init__(self):
                self.responses = [broken_result, repaired_result]
                self.calls = []

            def chat(self, system_prompt, user_prompt, temperature):
                self.calls.append({
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "temperature": temperature,
                })
                return json.dumps(self.responses.pop(0), ensure_ascii=False)

        llm = RepairingLLM()
        generator = TestGenerator(llm)
        filepath = generator.generate_and_save(
            api_doc="GET /health",
            output_dir=str(tmp_path),
            max_repair_attempts=1,
        )

        assert len(llm.calls) == 2
        assert "修复" in llm.calls[1]["user_prompt"]
        assert "def test_health():" in (
            tmp_path / filepath.split("\\")[-1].split("/")[-1]
        ).read_text(encoding="utf-8")
        report_file = next(tmp_path.glob("validation_report_*.json"))
        report = json.loads(report_file.read_text(encoding="utf-8"))
        assert report["repair_attempts_used"] == 1
        assert report["history"][0]["passed"] is False
        assert report["history"][1]["passed"] is True

    def test_auto_repair_after_pytest_failure(self, tmp_path):
        """Pytest 失败输出应反馈给 LLM，修复后重新执行。"""
        failed_result = {
            "test_cases": [{
                "id": "TC-001",
                "name": "failed assertion",
                "priority": "P0",
                "method": "GET",
                "endpoint": "/health",
                "expected_status": 200,
                "test_code": "def test_health():\n    assert False, 'first run failed'",
            }],
            "summary": {"total": 1},
        }
        repaired_result = {
            **failed_result,
            "test_cases": [{
                **failed_result["test_cases"][0],
                "test_code": "def test_health():\n    assert True",
            }],
        }

        class ExecutionRepairingLLM:
            provider = "execution-repair-test"

            def __init__(self):
                self.responses = [failed_result, repaired_result]
                self.prompts = []

            def chat(self, system_prompt, user_prompt, temperature):
                self.prompts.append(user_prompt)
                return json.dumps(self.responses.pop(0), ensure_ascii=False)

        llm = ExecutionRepairingLLM()
        generator = TestGenerator(llm)
        generator.generate_and_save(
            api_doc="GET /health",
            output_dir=str(tmp_path),
            base_url="http://127.0.0.1:1",
            execute_validation=True,
            max_repair_attempts=1,
            execution_timeout=10,
        )

        assert len(llm.prompts) == 2
        assert "1 failed" in llm.prompts[1]
        report_file = next(tmp_path.glob("validation_report_*.json"))
        report = json.loads(report_file.read_text(encoding="utf-8"))
        assert report["history"][0]["execution"]["returncode"] == 1
        assert report["history"][1]["execution"]["returncode"] == 0
        assert report["repair_attempts_used"] == 1

    def test_failed_validation_saves_report(self, tmp_path):
        """修复次数耗尽时不输出危险代码，但必须保存失败报告。"""
        broken_result = {
            "test_cases": [{
                "id": "TC-001",
                "name": "unsafe",
                "priority": "P0",
                "method": "GET",
                "endpoint": "/health",
                "expected_status": 200,
                "test_code": "import os\ndef test_unsafe(): os.system('whoami')",
            }],
            "summary": {"total": 1},
        }

        class BrokenLLM:
            provider = "broken-test"

            def chat(self, system_prompt, user_prompt, temperature):
                return json.dumps(broken_result, ensure_ascii=False)

        with pytest.raises(GeneratedTestValidationError):
            TestGenerator(BrokenLLM()).generate_and_save(
                api_doc="GET /health",
                output_dir=str(tmp_path),
                max_repair_attempts=0,
            )

        failed_reports = list(tmp_path.glob("validation_report_failed_*.json"))
        assert len(failed_reports) == 1
        report = json.loads(failed_reports[0].read_text(encoding="utf-8"))
        assert report["passed"] is False
        assert report["history"][0]["static_validation"]["passed"] is False
        assert not list(tmp_path.glob("test_generated_*.py"))


# ============================================================
#  Generated Code Validator 测试
# ============================================================

class TestGeneratedCodeValidator:
    """AST/语法检查及受限子进程执行。"""

    def test_rejects_syntax_error(self):
        result = {
            "test_cases": [{"id": "TC-001", "test_code": "def test_x(: pass"}]
        }

        validation = GeneratedTestValidator.validate_test_cases(result)

        assert validation["passed"] is False
        assert validation["issues"][0]["stage"] == "syntax"

    @pytest.mark.parametrize("test_code", [
        "import os\ndef test_x(): os.system('whoami')",
        "def test_x():\n    open('secret.txt').read()",
        "def test_x():\n    eval('1 + 1')",
        "def test_x(api):\n    getattr(api, 'session')",
        "import requests\ndef test_x(): requests.get('https://example.com')",
    ])
    def test_rejects_high_risk_operations(self, test_code):
        result = {"test_cases": [{"id": "TC-001", "test_code": test_code}]}

        validation = GeneratedTestValidator.validate_test_cases(result)

        assert validation["passed"] is False
        assert any(issue["stage"] == "ast_safety" for issue in validation["issues"])

    def test_executes_valid_pytest_in_isolated_process(self):
        execution = GeneratedTestValidator.execute_pytest(
            pytest_code="def test_generated():\n    assert 2 + 2 == 4\n",
            conftest_code="",
            timeout_seconds=10,
        )

        assert execution["passed"] is True
        assert execution["returncode"] == 0
        assert "1 passed" in execution["stdout"]
        assert "isolated_process" in execution["isolation"]

    def test_isolated_execution_enforces_timeout(self):
        execution = GeneratedTestValidator.execute_pytest(
            pytest_code=(
                "import time\n"
                "def test_slow():\n"
                "    time.sleep(5)\n"
            ),
            conftest_code="",
            timeout_seconds=0.2,
        )

        assert execution["passed"] is False
        assert execution["timed_out"] is True
        assert "超过" in execution["message"]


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

    def test_display_does_not_remove_scenario(self):
        """终端展示不能修改随后需要保存的测试数据。"""
        result = {
            "test_data_sets": {},
            "data_combinations": [
                {"scenario": "happy_path", "name": "张三"},
                {"scenario": "invalid_email", "email": "bad"},
            ],
        }
        original = deepcopy(result)

        TestDataGenerator._display_data_sets(result)

        assert result == original
        assert result["data_combinations"][0]["scenario"] == "happy_path"


# ============================================================
#  Windows 输出编码测试
# ============================================================

class TestWindowsEncoding:
    """UTF-8 输出配置在受限或不可重配流上也应安全。"""

    def test_configure_utf8_output_reconfigures_both_streams(self, monkeypatch):
        calls = []

        class FakeStream:
            def reconfigure(self, **kwargs):
                calls.append(kwargs)

        monkeypatch.setattr("main.sys.stdout", FakeStream())
        monkeypatch.setattr("main.sys.stderr", FakeStream())

        configure_utf8_output()

        assert calls == [
            {"encoding": "utf-8", "errors": "replace"},
            {"encoding": "utf-8", "errors": "replace"},
        ]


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
