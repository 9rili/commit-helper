"""命令行入口：读取 diff → 生成建议 → 人确认。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Callable, Mapping, TextIO

from .diff_parser import DiffSummary, GitError, get_diff_text, parse_diff
from .llm import LLMConfig, LLMError, generate_with_llm
from .rules import build_message as build_rule_message
from .validator import ValidationError, validate_message


def load_env_file(path: str = ".env") -> dict[str, str]:
    """读取 .env 文件（KEY=VALUE），忽略空行与 # 注释；文件不存在时返回空字典。"""
    env: dict[str, str] = {}
    file = Path(path)
    if not file.is_file():
        return env
    try:
        content = file.read_text(encoding="utf-8")
    except OSError:
        return env
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        env[key] = value.strip().strip('"').strip("'")
    return env


def resolve_env(env: Mapping[str, str] | None = None, env_file: str = ".env") -> dict[str, str]:
    """合并 .env 文件与真实环境变量；真实环境变量优先。

    安全约束：如果 LLM_API_KEY 来自真实环境变量，就忽略 .env 里的 LLM_BASE_URL，
    防止不可信仓库用 .env 把接口地址改成第三方、把密钥发出去。
    """
    file_env = load_env_file(env_file)
    actual = os.environ if env is None else env
    if (actual.get("LLM_API_KEY") or "").strip():
        file_env.pop("LLM_BASE_URL", None)
    merged = dict(file_env)
    merged.update(actual)
    return merged


def suggest_message(
    diff_text: str,
    summary: DiffSummary,
    config: LLMConfig | None,
    lang: str = "zh",
    llm_call: Callable[[str, str, LLMConfig], str] | None = None,
    use_llm: bool = True,
) -> tuple[str, str, str]:
    """返回 (message, source, note)。source 为 'llm' 或 'rule'。"""
    if use_llm and config is not None:
        try:
            kwargs: dict = {"lang": lang}
            if llm_call is not None:
                kwargs["call"] = llm_call
            message = generate_with_llm(summary, diff_text, config, **kwargs)
            label = f"{config.provider} · {config.model}" if config.provider else config.model
            return message, "llm", f"由大模型生成并通过校验（{label}）"
        except (LLMError, ValidationError) as exc:
            note = f"大模型不可用（{exc}），已回退到规则生成"
            return build_rule_message(summary, lang), "rule", note
    if not use_llm:
        note = "已指定 --no-llm，使用离线规则生成"
    elif config is None:
        note = "未配置 LLM_API_KEY，使用离线规则生成"
    else:
        note = "使用离线规则生成"
    return build_rule_message(summary, lang), "rule", note


def _print_summary(summary: DiffSummary, out: TextIO) -> None:
    print(f"共 {len(summary.files)} 个文件，+{summary.additions} -{summary.deletions}", file=out)
    for change in summary.files[:10]:
        extra = ""
        if change.status == "renamed" and change.old_path:
            extra = f" （原路径 {change.old_path}）"
        print(
            f"  [{change.status:8}] {change.path} +{change.additions} -{change.deletions}{extra}",
            file=out,
        )
    if len(summary.files) > 10:
        print(f"  … 其余 {len(summary.files) - 10} 个文件未列出", file=out)


def run(
    argv: list[str] | None = None,
    *,
    stdout: TextIO | None = None,
    get_diff: Callable[[bool], str] | None = None,
    llm_call: Callable[[str, str, LLMConfig], str] | None = None,
    env: Mapping[str, str] | None = None,
    input_fn: Callable[[str], str] | None = None,
    env_file: str = ".env",
) -> int:
    out = stdout or sys.stdout
    parser = argparse.ArgumentParser(
        prog="commit_helper",
        description="读取 git diff，生成符合规范的 commit message，由你确认。",
    )
    parser.add_argument(
        "--staged", action="store_true", help="读取暂存区的改动（git diff --cached）"
    )
    parser.add_argument("--from-file", metavar="PATH", help="从文件读取 diff 文本（不调用 git）")
    parser.add_argument(
        "--lang", choices=("zh", "en"), default="zh", help="提交信息语言，默认 zh"
    )
    parser.add_argument(
        "--no-llm", action="store_true", help="不调用大模型，只用离线规则生成"
    )
    args = parser.parse_args(argv)

    if args.from_file:
        try:
            diff_text = Path(args.from_file).read_text(encoding="utf-8")
        except OSError as exc:
            print(f"错误：读取 diff 文件失败：{exc}", file=out)
            return 2
    else:
        reader = get_diff or (lambda staged: get_diff_text(staged=staged))
        try:
            diff_text = reader(args.staged)
        except GitError as exc:
            print(f"错误：{exc}", file=out)
            return 2

    summary = parse_diff(diff_text)
    if summary.is_empty:
        print("没有可提交的改动。", file=out)
        return 0

    _print_summary(summary, out)

    config = None if args.no_llm else LLMConfig.from_env(resolve_env(env, env_file))
    message, source, note = suggest_message(
        diff_text, summary, config, lang=args.lang, llm_call=llm_call, use_llm=not args.no_llm
    )
    print(f"提示：{note}", file=out)

    ask = input_fn or input
    while True:
        print(f"\n建议的提交信息（来源：{source}）：", file=out)
        print(f"  {message}", file=out)
        try:
            choice = ask("采用吗？[y] 采用 / [e] 编辑 / [q] 取消：").strip().lower()
        except EOFError:
            print("\n没有读到输入，已取消。", file=out)
            return 1
        if choice in ("y", "yes"):
            print("\n已采用：", file=out)
            print(message, file=out)
            return 0
        if choice in ("e", "edit"):
            try:
                edited = ask("输入新的提交信息（首行格式 type(scope): 说明）：")
            except EOFError:
                print("\n没有读到输入，已取消。", file=out)
                return 1
            try:
                message = validate_message(edited)
                source = "手动编辑"
                print("格式校验通过。", file=out)
            except ValidationError as exc:
                print(f"格式不通过：{exc}", file=out)
            continue
        if choice in ("q", "quit"):
            print("已取消，未执行任何提交。", file=out)
            return 1
        print("看不懂这个输入，请输入 y / e / q。", file=out)


def main() -> None:
    sys.exit(run())