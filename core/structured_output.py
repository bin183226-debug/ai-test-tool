"""LLM 结构化输出的提取、保守修复与校验错误。"""

import json
import re
from typing import Any


class StructuredOutputError(ValueError):
    """LLM 输出无法修复为合法 JSON。"""


class StructuredOutputParser:
    """从纯 JSON、Markdown 代码块或带说明文字的响应中提取 JSON。"""

    _FENCE_PATTERN = re.compile(
        r"^\s*```(?:json)?\s*(.*?)\s*```\s*$",
        re.IGNORECASE | re.DOTALL,
    )

    @classmethod
    def parse(cls, raw_response: Any) -> Any:
        if isinstance(raw_response, (dict, list)):
            return raw_response
        if not isinstance(raw_response, str):
            raise StructuredOutputError(
                f"Expected JSON text, dict or list, got {type(raw_response).__name__}"
            )

        text = raw_response.strip().lstrip("\ufeff")
        fence_match = cls._FENCE_PATTERN.match(text)
        if fence_match:
            text = fence_match.group(1).strip()

        candidates = [text]
        extracted = cls._extract_balanced_json(text)
        if extracted and extracted != text:
            candidates.append(extracted)

        errors = []
        for candidate in candidates:
            for repaired_candidate in cls._candidate_repairs(candidate):
                try:
                    return json.loads(repaired_candidate)
                except json.JSONDecodeError as error:
                    errors.append(
                        f"line {error.lineno}, column {error.colno}: {error.msg}"
                    )

        latest_error = errors[-1] if errors else "no JSON object or array found"
        raise StructuredOutputError(f"Invalid structured JSON output: {latest_error}")

    @classmethod
    def _candidate_repairs(cls, candidate: str):
        """只修复不改变值语义的常见格式问题。"""
        yield candidate
        without_trailing_commas = cls._remove_trailing_commas(candidate)
        if without_trailing_commas != candidate:
            yield without_trailing_commas

    @staticmethod
    def _remove_trailing_commas(text: str):
        """只删除 JSON 字符串之外、闭括号之前的尾随逗号。"""
        output = []
        in_string = False
        escaped = False
        index = 0

        while index < len(text):
            character = text[index]

            if in_string:
                output.append(character)
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
                index += 1
                continue

            if character == '"':
                in_string = True
                output.append(character)
                index += 1
                continue

            if character == ",":
                lookahead = index + 1
                while lookahead < len(text) and text[lookahead].isspace():
                    lookahead += 1
                if lookahead < len(text) and text[lookahead] in "}]":
                    index += 1
                    continue

            output.append(character)
            index += 1

        return "".join(output)

    @staticmethod
    def _extract_balanced_json(text: str):
        """提取首个括号平衡的 JSON 对象或数组，正确处理字符串转义。"""
        start = None
        opening = None
        closing = None
        depth = 0
        in_string = False
        escaped = False

        for index, character in enumerate(text):
            if start is None:
                if character in "{[":
                    start = index
                    opening = character
                    closing = "}" if character == "{" else "]"
                    depth = 1
                continue

            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
                continue

            if character == '"':
                in_string = True
            elif character == opening:
                depth += 1
            elif character == closing:
                depth -= 1
                if depth == 0:
                    return text[start:index + 1]

        return None
