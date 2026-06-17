"""
LLM 客户端 - 多 Provider 适配层
支持 OpenAI、Claude、Demo（离线）三种模式
"""

import json
from typing import Optional
from rich.console import Console

console = Console()


class LLMClient:
    """统一的 LLM 调用客户端"""

    def __init__(self, provider: str = "demo", api_key: Optional[str] = None, model: Optional[str] = None):
        """
        初始化 LLM 客户端

        Args:
            provider: 提供商，支持 "openai" / "claude" / "demo"
            api_key: API Key（Demo 模式可不传）
            model: 模型名称（不传则使用默认）
        """
        self.provider = provider.lower()
        self.api_key = api_key
        self.model = model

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
            import os
            self.client = openai.OpenAI(
                api_key=self.api_key or os.environ.get("OPENAI_API_KEY")
            )
            self.model = self.model or "gpt-4o"
            console.print(f"[green]✓ OpenAI client initialized (model: {self.model})[/green]")
        except ImportError:
            raise ImportError("Please install openai: pip install openai")

    def _init_claude(self):
        """初始化 Claude 客户端"""
        try:
            import anthropic
            import os
            self.client = anthropic.Anthropic(
                api_key=self.api_key or os.environ.get("ANTHROPIC_API_KEY")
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
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content

    def _claude_chat(self, system_prompt: str, user_prompt: str, temperature: float) -> str:
        """Claude 调用"""
        response = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            temperature=temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.content[0].text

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
        """Demo: 测试数据构造结果（94维：10个字段，每字段7-11个测试数据点）"""
        return json.dumps({
            "test_data_sets": {
                "name": {
                    "valid": ["张三", "John Doe", "A", "李", "Maria Garcia-Lopez"],
                    "boundary": ["", " "],
                    "invalid": [None, 123, "!@#$%"]
                },
                "username": {
                    "valid": ["zhangsan", "john_doe", "admin001", "user-test"],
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
                    "invalid": [None, "abc-phone", "12345", "1234567890123456"]
                },
                "website": {
                    "valid": ["hildegard.org", "www.example.com", "https://test.io", "sub.domain.co.uk"],
                    "boundary": ["", "a"],
                    "invalid": [None, "http://", "not a url!", "ftp://invalid"]
                },
                "id": {
                    "valid": [1, 42, 999, 10000],
                    "boundary": [0, -1, 2147483647],
                    "invalid": ["abc", None, 3.14]
                },
                "company_name": {
                    "valid": ["Romaguera-Crona", "Test Corp", "ABC有限公司"],
                    "boundary": ["", "A"],
                    "invalid": [None, 12345, "!@# Corp"]
                },
                "address_city": {
                    "valid": ["Gwenborough", "北京", "New York City", "São Paulo"],
                    "boundary": ["", "X"],
                    "invalid": [None, 999, "City!@#"]
                },
                "address_zipcode": {
                    "valid": ["92998-3874", "100000", "00000", "SW1A 1AA"],
                    "boundary": ["", "0"],
                    "invalid": [None, "ABCDE", "12345678901", "12@45"]
                },
                "address_street": {
                    "valid": ["Kulas Light", "123 Main St", "中山路", "Calle Mayor 42"],
                    "boundary": ["", " "],
                    "invalid": [None, 42, "Street!@#"]
                }
            },
            "data_combinations": [
                {"name": "张三", "username": "zhangsan", "email": "zhang@test.com", "phone": "13800001234", "id": 1, "scenario": "happy_path"},
                {"name": "", "username": "valid_user", "email": "valid@test.com", "phone": "13800001234", "id": 1, "scenario": "empty_name"},
                {"name": "Test", "username": "valid_user", "email": "invalid-email", "phone": "13800001234", "id": 1, "scenario": "invalid_email"},
                {"name": "Test", "username": "valid_user", "email": "valid@test.com", "phone": "13800001234", "id": -1, "scenario": "negative_id"},
                {"name": "Test", "username": "", "email": "valid@test.com", "phone": "13800001234", "id": 1, "scenario": "empty_username"},
                {"name": "Test", "username": "valid_user", "email": "valid@test.com", "phone": "abc", "id": 1, "scenario": "invalid_phone"},
            ],
            "metadata": {
                "total_fields": 10,
                "total_data_points": 94,
                "breakdown": {
                    "name": {"valid": 5, "boundary": 2, "invalid": 3, "total": 10},
                    "username": {"valid": 4, "boundary": 2, "invalid": 3, "total": 9},
                    "email": {"valid": 3, "boundary": 3, "invalid": 4, "total": 10},
                    "phone": {"valid": 3, "boundary": 2, "invalid": 4, "total": 9},
                    "website": {"valid": 4, "boundary": 2, "invalid": 4, "total": 10},
                    "id": {"valid": 4, "boundary": 3, "invalid": 3, "total": 10},
                    "company_name": {"valid": 3, "boundary": 2, "invalid": 3, "total": 8},
                    "address_city": {"valid": 4, "boundary": 2, "invalid": 3, "total": 9},
                    "address_zipcode": {"valid": 4, "boundary": 2, "invalid": 4, "total": 10},
                    "address_street": {"valid": 4, "boundary": 2, "invalid": 3, "total": 9}
                },
                "total_valid": 38,
                "total_boundary": 22,
                "total_invalid": 34,
                "methodology": "等价类划分(valid) + 边界值分析(boundary) + 异常值注入(invalid)"
            }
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
