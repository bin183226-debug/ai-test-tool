"""
测试用例生成 - Prompt 模板
通过精心设计的提示词，引导 LLM 生成结构化、可执行的测试用例
"""


SYSTEM_PROMPT = """你是一名资深的软件测试工程师，擅长接口测试用例设计。
你的任务是根据提供的 API 文档，生成全面、结构化的测试用例。

## 你的专业能力：
1. 精通黑盒测试方法（等价类划分、边界值分析、判定表、场景法）
2. 熟悉 RESTful API 测试最佳实践
3. 能够识别潜在的异常场景和边界条件
4. 生成的测试代码必须是可直接运行的 Pytest 代码

## 输出要求：
- 必须以 JSON 格式输出
- 每个测试用例包含：id, name, description, priority, method, endpoint, expected_status, assertions, test_code
- test_code 必须是完整的、可直接运行的 Python/Pytest 函数
- 优先级分为：P0（核心功能）、P1（重要功能）、P2（边界/异常）"""


def build_test_case_prompt(api_doc: str, extra_requirements: str = "") -> str:
    """
    构建测试用例生成的 User Prompt

    Args:
        api_doc: API 文档内容（JSON/文本均可）
        extra_requirements: 额外的测试要求

    Returns:
        格式化后的 prompt 字符串
    """
    prompt = f"""请根据以下 API 文档生成测试用例：

## API 文档
```
{api_doc}
```

## 测试用例设计要求
1. **正常场景**：验证接口在合法输入下的正确行为
2. **异常场景**：验证接口在非法输入下的错误处理（缺少必填字段、类型错误、越界值等）
3. **边界值**：针对数值型字段，测试最小值、最大值、临界值
4. **数据驱动**：对同一接口的多组测试数据，使用 @pytest.mark.parametrize
5. **断言完整性**：每个用例至少包含状态码断言 + 业务字段断言

## 输出格式（严格 JSON）
```json
{{
  "test_cases": [
    {{
      "id": "TC-001",
      "name": "测试用例名称",
      "description": "详细描述",
      "priority": "P0/P1/P2",
      "method": "GET/POST/PUT/DELETE",
      "endpoint": "/api/xxx",
      "expected_status": 200,
      "assertions": ["断言1", "断言2"],
      "test_code": "def test_xxx(api):\\n    ..."
    }}
  ],
  "summary": {{
    "total": 数量,
    "by_priority": {{"P0": n, "P1": n, "P2": n}},
    "by_method": {{"GET": n, "POST": n}},
    "coverage": "覆盖说明"
  }}
}}
```"""

    if extra_requirements:
        prompt += f"\n\n## 额外要求\n{extra_requirements}"

    return prompt
