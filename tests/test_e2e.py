"""AI Test Tool 端到端测试。

验证完整链路：启动本地 API -> CLI 生成测试 -> Pytest 执行生成测试。
整个测试不访问公网，结果可重复。
"""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


class DemoAPIHandler(BaseHTTPRequestHandler):
    """实现 Demo 生成用例所依赖的用户接口。"""

    USERS = {
        user_id: {
            "id": user_id,
            "name": f"User {user_id}",
            "email": f"user{user_id}@example.com",
            "phone": "13800000000",
            "website": "example.com",
        }
        for user_id in (1, 5, 10)
    }

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        if not content_length:
            return {}
        return json.loads(self.rfile.read(content_length).decode("utf-8"))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/users":
            self._send_json(200, list(self.USERS.values()))
            return

        if path.startswith("/users/"):
            try:
                user_id = int(path.rsplit("/", 1)[-1])
            except ValueError:
                self._send_json(404, {"error": "user not found"})
                return

            user = self.USERS.get(user_id)
            if user:
                self._send_json(200, user)
            else:
                self._send_json(404, {"error": "user not found"})
            return

        self._send_json(404, {"error": "route not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/users":
            self._send_json(404, {"error": "route not found"})
            return

        payload = self._read_json()
        if not payload.get("name"):
            self._send_json(422, {"error": "name is required"})
            return

        self._send_json(201, {**payload, "id": 11})

    def do_PUT(self):
        if urlparse(self.path).path != "/users/1":
            self._send_json(404, {"error": "user not found"})
            return

        payload = self._read_json()
        self._send_json(200, {**payload, "id": 1})

    def do_DELETE(self):
        if urlparse(self.path).path == "/users/1":
            self._send_json(200, {})
        else:
            self._send_json(404, {"error": "user not found"})

    def log_message(self, format, *args):
        """关闭测试期间的 HTTP 访问日志。"""


def _run(command, cwd, env, timeout=30):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def test_generate_and_execute_tests_end_to_end(tmp_path):
    """生成的测试应能在独立 Pytest 进程中完成真实 HTTP 调用。"""
    project_root = Path(__file__).resolve().parents[1]
    output_dir = tmp_path / "generated"
    pytest_config = tmp_path / "pytest.ini"
    pytest_config.write_text("[pytest]\n", encoding="utf-8")

    server = ThreadingHTTPServer(("127.0.0.1", 0), DemoAPIHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    try:
        generate_result = _run(
            [
                sys.executable,
                "main.py",
                "generate",
                "--input",
                "examples/api_doc_sample.json",
                "--demo",
                "--base-url",
                base_url,
                "--execute-validation",
                "--max-repair-attempts",
                "1",
                "--execution-timeout",
                "15",
                "--output",
                str(output_dir),
            ],
            cwd=project_root,
            env=env,
        )

        assert generate_result.returncode == 0, (
            "CLI 生成测试失败：\n"
            f"STDOUT:\n{generate_result.stdout}\nSTDERR:\n{generate_result.stderr}"
        )

        generated_tests = list(output_dir.glob("test_generated_*.py"))
        assert len(generated_tests) == 1
        assert (output_dir / "conftest.py").exists()
        validation_reports = list(output_dir.glob("validation_report_*.json"))
        assert len(validation_reports) == 1
        validation_report = json.loads(
            validation_reports[0].read_text(encoding="utf-8")
        )
        assert validation_report["passed"] is True
        assert validation_report["execution_enabled"] is True
        assert validation_report["history"][0]["execution"]["returncode"] == 0

        pytest_result = _run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                str(generated_tests[0]),
                "-c",
                str(pytest_config),
            ],
            cwd=project_root,
            env=env,
        )

        assert pytest_result.returncode == 0, (
            "生成测试未能直接运行：\n"
            f"STDOUT:\n{pytest_result.stdout}\nSTDERR:\n{pytest_result.stderr}"
        )
        assert "9 passed" in pytest_result.stdout
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)


def test_cli_runs_when_parent_console_uses_gbk(tmp_path):
    """Windows 常见 GBK 环境下输出中文和 emoji 不应触发编码异常。"""
    project_root = Path(__file__).resolve().parents[1]
    output_dir = tmp_path / "gbk-output"
    env = os.environ.copy()
    env.pop("PYTHONUTF8", None)
    env["PYTHONIOENCODING"] = "gbk"

    result = _run(
        [
            sys.executable,
            "main.py",
            "generate",
            "--input",
            "examples/api_doc_sample.json",
            "--demo",
            "--output",
            str(output_dir),
        ],
        cwd=project_root,
        env=env,
    )

    assert result.returncode == 0, (
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    assert "UnicodeEncodeError" not in result.stderr
    assert list(output_dir.glob("test_generated_*.py"))
