"""生成测试代码的静态检查与受限子进程执行。"""

import ast
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List


def _tail_output(value, limit=10000):
    """将 subprocess 输出规范化为可序列化的 UTF-8 文本。"""
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return str(value)[-limit:]


class _SafetyVisitor(ast.NodeVisitor):
    """拦截生成测试中不需要且风险较高的 Python 能力。"""

    ALLOWED_IMPORTS = {"pytest"}
    BLOCKED_NAMES = {
        "__import__",
        "breakpoint",
        "compile",
        "eval",
        "exec",
        "getattr",
        "globals",
        "input",
        "locals",
        "open",
        "setattr",
        "delattr",
        "vars",
    }
    BLOCKED_ATTRIBUTES = {
        "chmod",
        "connect",
        "open",
        "popen",
        "remove",
        "rename",
        "replace",
        "rmdir",
        "rmtree",
        "run",
        "send",
        "sendall",
        "session",
        "system",
        "unlink",
        "write_bytes",
        "write_text",
    }

    def __init__(self):
        self.issues: List[Dict] = []

    def _add_issue(self, node, message):
        self.issues.append({
            "stage": "ast_safety",
            "line": getattr(node, "lineno", None),
            "column": getattr(node, "col_offset", None),
            "message": message,
        })

    def visit_Import(self, node):
        for alias in node.names:
            root_module = alias.name.split(".", 1)[0]
            if root_module not in self.ALLOWED_IMPORTS:
                self._add_issue(node, f"禁止导入模块: {alias.name}")
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        root_module = (node.module or "").split(".", 1)[0]
        if root_module not in self.ALLOWED_IMPORTS:
            self._add_issue(node, f"禁止从模块导入: {node.module}")
        self.generic_visit(node)

    def visit_Name(self, node):
        if node.id in self.BLOCKED_NAMES:
            self._add_issue(node, f"禁止使用名称: {node.id}")
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if node.attr.startswith("__"):
            self._add_issue(node, f"禁止访问双下划线属性: {node.attr}")
        elif node.attr in self.BLOCKED_ATTRIBUTES:
            self._add_issue(node, f"禁止调用高风险属性: {node.attr}")
        self.generic_visit(node)


class GeneratedTestValidator:
    """校验 LLM 生成的测试代码，并在临时目录中执行 Pytest。"""

    @staticmethod
    def validate_test_cases(result: dict) -> dict:
        issues = []

        for test_case in result.get("test_cases", []):
            test_id = test_case.get("id", "unknown")
            test_code = test_case.get("test_code", "")
            try:
                syntax_tree = ast.parse(test_code, filename=f"<{test_id}>")
                compile(syntax_tree, filename=f"<{test_id}>", mode="exec")
            except SyntaxError as error:
                issues.append({
                    "test_id": test_id,
                    "stage": "syntax",
                    "line": error.lineno,
                    "column": error.offset,
                    "message": error.msg,
                })
                continue

            visitor = _SafetyVisitor()
            visitor.visit(syntax_tree)
            for issue in visitor.issues:
                issues.append({"test_id": test_id, **issue})

        return {
            "passed": not issues,
            "checked_test_cases": len(result.get("test_cases", [])),
            "issues": issues,
        }

    @staticmethod
    def execute_pytest(pytest_code: str, conftest_code: str,
                       timeout_seconds: float = 30.0) -> dict:
        """在临时目录和独立 Python 进程中执行生成的测试。"""
        started_at = time.monotonic()

        with tempfile.TemporaryDirectory(prefix="ai-test-tool-sandbox-") as sandbox_dir:
            sandbox_path = Path(sandbox_dir)
            (sandbox_path / "test_generated.py").write_text(
                pytest_code, encoding="utf-8"
            )
            (sandbox_path / "conftest.py").write_text(
                conftest_code, encoding="utf-8"
            )
            (sandbox_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")

            allowed_environment_keys = {
                "COMSPEC",
                "PATH",
                "PATHEXT",
                "SYSTEMDRIVE",
                "SYSTEMROOT",
                "TEMP",
                "TMP",
                "WINDIR",
            }
            sandbox_env = {
                key: value
                for key, value in os.environ.items()
                if key.upper() in allowed_environment_keys
            }
            sandbox_env.update({
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUTF8": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            })

            command = [
                sys.executable,
                "-I",
                "-m",
                "pytest",
                "-q",
                "test_generated.py",
                "-c",
                "pytest.ini",
                "-p",
                "no:cacheprovider",
            ]

            try:
                completed = subprocess.run(
                    command,
                    cwd=sandbox_path,
                    env=sandbox_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                    check=False,
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW
                        if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW")
                        else 0
                    ),
                )
            except subprocess.TimeoutExpired as error:
                return {
                    "passed": False,
                    "stage": "sandbox_execution",
                    "timed_out": True,
                    "returncode": None,
                    "duration_seconds": round(time.monotonic() - started_at, 3),
                    "stdout": _tail_output(error.stdout),
                    "stderr": _tail_output(error.stderr),
                    "message": f"Pytest 执行超过 {timeout_seconds} 秒",
                    "isolation": "temporary_directory+isolated_process+minimal_env+timeout",
                }

            return {
                "passed": completed.returncode == 0,
                "stage": "sandbox_execution",
                "timed_out": False,
                "returncode": completed.returncode,
                "duration_seconds": round(time.monotonic() - started_at, 3),
                "stdout": _tail_output(completed.stdout),
                "stderr": _tail_output(completed.stderr),
                "message": (
                    "Pytest 执行通过"
                    if completed.returncode == 0
                    else "Pytest 执行失败"
                ),
                "isolation": "temporary_directory+isolated_process+minimal_env+timeout",
            }
