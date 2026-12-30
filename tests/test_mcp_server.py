"""mcp_server 的测试：不联网、不起子进程，用 StringIO 模拟 stdio。"""

from __future__ import annotations

import io
import json
import unittest
from unittest import mock

from commit_helper import mcp_server

DIFF = """diff --git a/readme.txt b/readme.txt
--- a/readme.txt
+++ b/readme.txt
@@ -1 +1 @@
-a
+b
"""


class HandleMessageTest(unittest.TestCase):
    def test_initialize(self):
        resp = mcp_server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        )
        self.assertEqual(resp["id"], 1)
        self.assertEqual(resp["result"]["serverInfo"]["name"], "commit-helper")
        self.assertIn("tools", resp["result"]["capabilities"])

    def test_notification_gets_no_reply(self):
        resp = mcp_server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.assertIsNone(resp)

    def test_tools_list(self):
        resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = resp["result"]["tools"]
        self.assertEqual(tools[0]["name"], "suggest_commit_message")
        self.assertIn("inputSchema", tools[0])

    def test_unknown_method(self):
        resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "foo/bar"})
        self.assertEqual(resp["error"]["code"], -32601)

    def test_bad_request(self):
        resp = mcp_server.handle_message({"id": 1})
        self.assertEqual(resp["error"]["code"], -32600)

    def test_unknown_tool(self):
        resp = mcp_server.handle_message(
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "x"}}
        )
        self.assertEqual(resp["error"]["code"], -32602)


class CallToolTest(unittest.TestCase):
    def test_repo_git_error_returns_is_error(self):
        with mock.patch.object(
            mcp_server, "get_diff_text", side_effect=mcp_server.GitError("不是 git 仓库")
        ):
            result = mcp_server.call_tool({})
        self.assertTrue(result["isError"])
        self.assertIn("不是 git 仓库", result["content"][0]["text"])

    def test_empty_diff(self):
        with mock.patch.object(mcp_server, "get_diff_text", return_value=""):
            result = mcp_server.call_tool({"use_llm": False})
        self.assertIn("没有可提交的改动", result["content"][0]["text"])

    def test_rule_mode_and_arguments_passed_to_git(self):
        with mock.patch.object(mcp_server, "get_diff_text", return_value=DIFF) as git:
            result = mcp_server.call_tool(
                {"repo_path": "D:/repo", "staged": False, "use_llm": False}
            )
        git.assert_called_once_with(repo_dir="D:/repo", staged=False)
        self.assertFalse(result["isError"])
        text = result["content"][0]["text"]
        self.assertIn("来源：rule", text)
        self.assertIn("docs: 更新 readme.txt 文档", text)

    def test_tool_call_returns_suggestion_text(self):
        with mock.patch.object(mcp_server, "get_diff_text", return_value=DIFF), mock.patch.object(
            mcp_server,
            "suggest_message",
            return_value=("docs(readme): 更新说明", "llm", "由大模型生成并通过校验（火山方舟 · x）"),
        ):
            result = mcp_server.call_tool({"lang": "zh"})
        text = result["content"][0]["text"]
        self.assertIn("由大模型生成并通过校验", text)
        self.assertIn("docs(readme): 更新说明", text)


class ServeTest(unittest.TestCase):
    def test_line_protocol(self):
        lines = "\n".join(
            [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "suggest_commit_message", "arguments": {}},
                    }
                ),
            ]
        ) + "\n"
        out = io.StringIO()
        calls = []

        def fake_tool(args):
            calls.append(args)
            return {"content": [{"type": "text", "text": "ok"}], "isError": False}

        mcp_server.serve(io.StringIO(lines), out, fake_tool)
        resps = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(resps), 3)  # 通知没有回复
        self.assertEqual(resps[0]["id"], 1)
        self.assertEqual(resps[1]["result"]["tools"][0]["name"], "suggest_commit_message")
        self.assertEqual(resps[2]["result"]["content"][0]["text"], "ok")
        self.assertEqual(calls, [{}])

    def test_bad_json_gets_parse_error(self):
        out = io.StringIO()
        mcp_server.serve(io.StringIO("not json\n"), out)
        resp = json.loads(out.getvalue())
        self.assertEqual(resp["error"]["code"], -32700)


if __name__ == "__main__":
    unittest.main()
