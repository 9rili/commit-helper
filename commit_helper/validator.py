"""校验并规范化提交信息（Conventional Commits 的一个子集）。"""

from __future__ import annotations

import re

TYPES = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)

MAX_SUBJECT_LEN = 72
MAX_TOTAL_LEN = 1000

_SUBJECT_RE = re.compile(
    r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()\s]+)\))?(?P<breaking>!)?: (?P<subject>.+)$"
)
_PREFIX_RE = re.compile(r"^(?:commit\s*message|提交信息|提交说明)\s*[:：]\s*", re.IGNORECASE)


class ValidationError(ValueError):
    """提交信息不符合规范。"""


def validate_message(raw: str) -> str:
    """校验提交信息，合法则返回规范化后的文本，否则抛 ValidationError。"""
    msg = (raw or "").strip()
    if not msg:
        raise ValidationError("提交信息为空")
    if len(msg) > MAX_TOTAL_LEN:
        raise ValidationError(f"提交信息过长（{len(msg)} > {MAX_TOTAL_LEN}）")

    lines = msg.splitlines()
    subject_line = lines[0]
    match = _SUBJECT_RE.match(subject_line)
    if not match:
        raise ValidationError(
            "首行必须形如 'type(scope): 说明'，例如 'feat(cli): 支持读取暂存区 diff'"
        )
    if match.group("type") not in TYPES:
        raise ValidationError(
            f"未知类型 {match.group('type')!r}，可选：{'/'.join(TYPES)}"
        )
    if not match.group("subject").strip():
        raise ValidationError("冒号后面的说明不能为空")
    if len(subject_line) > MAX_SUBJECT_LEN:
        raise ValidationError(
            f"首行过长（{len(subject_line)} > {MAX_SUBJECT_LEN} 字符）"
        )

    cleaned_lines = [line.rstrip() for line in lines]
    return "\n".join(cleaned_lines).strip()


def extract_first_message(raw: str) -> str:
    """从模型输出里提取候选提交信息（剥掉 ``` 代码块、引号、'提交信息：' 前缀）。"""
    text = (raw or "").strip()
    if not text:
        return ""
    fence = re.search(r"```[a-zA-Z]*\s*\n(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    text = _PREFIX_RE.sub("", text)
    text = text.strip().strip('"').strip("'").strip()
    return text