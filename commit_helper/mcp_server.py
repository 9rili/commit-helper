"""MCP 服务器（stdio）：把 commit-helper 暴露成 AI 客户端可调用的 MCP 工具。

MCP（Model Context Protocol）的 stdio 传输：每行一条 JSON-RPC 2.0 消息。
只实现一个工具 suggest_commit_message；只依赖标准库。
注意：stdout 只能输出协议消息，任何调试信息都不能打印到 stdout。

启动方式：python -m commit_helper.mcp_server
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

from .cli import resolve_env, suggest_message
from .diff_parser import GitError, get_diff_text, parse_diff
from .llm import LLMConfig

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "commit-helper"
SERVER_VERSION = "0.1.0"

TOOL_NAME = "suggest_commit_message"

TOOLS: list[dict[str, Any]] = [
    {
        "name": TOOL_NAME,
        "description": (
            "读取某个 git 仓库的改动（默认暂存区），生成符合 Conventional Commits 规范的提交信息。"
            "只返回建议文本，不会执行 git commit/push。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "git 仓库路径，默认当前目录"},
                "staged": {
                    "type": "boolean",
                    "description": "true 读暂存区（git diff --cached），false 读工作区未暂存改动；默认 true",
                },
                "lang": {"type": "string", "enum": ["zh", "en"], "description": "提交信息语言，默认 zh"},
                "use_llm": {
                    "type": "boolean",
                    "description": "是否调用大模型；false 时只用离线规则，默认 true",
                },
            },
        },
    }
]


def _tool_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def call_tool(arguments: dict[str, Any]) -> dict[str, Any]:
    """执行 suggest_commit_message 工具，返回 MCP 的 CallToolResult 结构。"""
    repo_path = str(arguments.get("repo_path") or ".").strip() or "."
    staged = bool(arguments.get("staged", True))
    lang = arguments.get("lang") or "zh"
    use_llm = bool(arguments.get("use_llm", True))

    try:
        diff_text = get_diff_text(repo_dir=repo_path, staged=staged)
    except GitError as exc:
        return _tool_result(f"错误：{exc}", is_error=True)

    summary = parse_diff(diff_text)
    if summary.is_empty:
        return _tool_result("没有可提交的改动。")

    config = None if not use_llm else LLMConfig.from_env(resolve_env())
    message, source, note = suggest_message(
        diff_text, summary, config, lang=lang, use_llm=use_llm
    )
    text = f"{note}\n\n建议的提交信息（来源：{source}）：\n{message}"
    return _tool_result(text)


def handle_message(
    msg: Any, tool: Callable[[dict[str, Any]], dict[str, Any]] = call_tool
) -> dict[str, Any] | None:
    """处理一条 JSON-RPC 消息，返回要写回的响应；通知类消息返回 None。"""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }
    method = msg.get("method")
    msg_id = msg.get("id")
    if msg_id is None:
        # 没有 id 的是通知（如 notifications/initialized），不需要回复
        return None

    if method == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params") or {}
        if params.get("name") != TOOL_NAME:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"未知工具：{params.get('name')}"},
            }
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "arguments 必须是对象"},
            }
        result = tool(args)
    else:
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def serve(
    instream: TextIO,
    outstream: TextIO,
    tool: Callable[[dict[str, Any]], dict[str, Any]] = call_tool,
) -> None:
    """从 instream 逐行读 JSON-RPC 消息，处理并写到 outstream，直到输入结束。"""
    for line in instream:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            resp = handle_message(msg, tool)
        if resp is not None:
            outstream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            outstream.flush()


def main() -> None:
    serve(sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
