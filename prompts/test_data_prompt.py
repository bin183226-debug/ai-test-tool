"""
测试数据构造 - Prompt 模板
引导 LLM 根据字段定义生成多维度测试数据
"""

SYSTEM_PROMPT = """你是一名测试数据专家，擅长根据接口字段定义构造全面的测试数据集。
你需要为每个字段生成：正常值、边界值、异常值三类数据，并组合成完整的测试数据集。

## 输出要求：
- 必须以 JSON 格式输出
- 每个字段包含 valid（正常）、boundary（边界）、invalid（异常）三组数据
- 最终组合成多组完整的 data_combinations，每组标注 scenario（场景标签）
- 数据应具有真实性和代表性"""


def build_test_data_prompt(api_doc: str, fields: list = None) -> str:
    """
    构建测试数据生成的 User Prompt

    Args:
        api_doc: API 文档内容
        fields: 需要生成数据的字段列表（不传则自动识别）

    Returns:
        格式化后的 prompt 字符串
    """
    fields_instruction = ""
    if fields:
        fields_instruction = f"\n## 重点关注字段\n{', '.join(fields)}"

    return f"""请根据以下 API 文档，为接口的请求参数生成测试数据集：

## API 文档
```
{api_doc}
```
{fields_instruction}

## 数据构造要求
1. **正常值（valid）**：3-5 个典型的合法输入
2. **边界值（boundary）**：2-3 个边界条件（空值、极值、临界值）
3. **异常值（invalid）**：2-3 个非法输入（类型错误、格式错误、None）
4. **数据组合（data_combinations）**：将上述数据组合成 4-6 组完整的测试数据，每组标注场景标签

## 输出格式（严格 JSON）
```json
{{
  "test_data_sets": {{
    "field_name": {{
      "valid": [...],
      "boundary": [...],
      "invalid": [...]
    }}
  }},
  "data_combinations": [
    {{"field1": "value1", "field2": "value2", ..., "scenario": "场景描述"}}
  ]
}}
```"""
