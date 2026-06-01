"""
缺陷分析 - Prompt 模板
引导 LLM 分析测试失败日志，定位根因并给出修复建议
"""

SYSTEM_PROMPT = """你是一名资深的 QA 工程师和调试专家，擅长分析测试失败的根本原因。
你需要从错误日志中提取关键信息，定位问题根因，并给出可操作的修复建议。

## 分析维度：
1. **错误分类**：断言失败 / 环境问题 / 接口变更 / 数据问题 / 代码Bug
2. **根因定位**：直接原因 + 深层原因
3. **影响评估**：严重程度（P0-P2）+ 影响范围
4. **修复建议**：具体可操作的修复步骤
5. **预防措施**：如何避免类似问题再次发生"""


def build_defect_prompt(error_log: str, test_code: str = "", api_doc: str = "") -> str:
    """
    构建缺陷分析的 User Prompt

    Args:
        error_log: 测试失败的错误日志
        test_code: 失败的测试代码（可选）
        api_doc: 相关的 API 文档（可选）

    Returns:
        格式化后的 prompt 字符串
    """
    prompt = f"""请分析以下测试失败日志，定位根因并给出修复建议：

## 错误日志
```
{error_log}
```"""

    if test_code:
        prompt += f"""

## 失败的测试代码
```python
{test_code}
```"""

    if api_doc:
        prompt += f"""

## 相关 API 文档
```
{api_doc}
```"""

    prompt += """

## 输出要求
请以 JSON 格式输出分析结果：
```json
{
  "defect_analysis": {
    "error_type": "错误类型",
    "error_message": "错误信息摘要",
    "root_cause": "根本原因分析",
    "impact": "影响评估及严重程度",
    "fix_suggestions": ["修复建议1", "修复建议2"],
    "related_test_cases": ["可能相关的测试用例"],
    "prevention": "预防措施"
  }
}
```"""

    return prompt
