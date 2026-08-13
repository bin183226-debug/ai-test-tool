"""生成测试失败后的自动修复 Prompt。"""

import json


SYSTEM_PROMPT = """你是一名资深 Python 测试开发工程师。
你的任务是根据静态检查或 Pytest 执行反馈，修复已生成的测试用例。

必须遵守：
1. 返回完整的测试用例结果 JSON，结构与输入完全一致
2. test_code 必须是合法且可直接执行的 Pytest 函数
3. 测试只能通过 api fixture 访问被测接口
4. 禁止文件操作、子进程、动态执行、系统命令和额外网络客户端
5. 不要返回 Markdown 代码块或解释文字
"""


def build_repair_prompt(api_doc: str, current_result: dict,
                        validation_feedback: dict) -> str:
    """构建包含原始文档、当前结果及失败反馈的修复请求。"""
    return f"""请修复以下生成测试，使其通过所有检查。

## 原始 API 文档
{api_doc}

## 当前测试用例 JSON
{json.dumps(current_result, ensure_ascii=False, indent=2)}

## 校验或执行失败反馈
{json.dumps(validation_feedback, ensure_ascii=False, indent=2)}

请仅返回修复后的完整 JSON。"""
