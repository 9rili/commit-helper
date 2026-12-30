"""规则式提交信息生成：不依赖大模型的离线回退。"""

from __future__ import annotations

import os

from .diff_parser import DiffSummary, FileChange
from .validator import MAX_SUBJECT_LEN, ValidationError, validate_message

SOURCE_EXTS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".h", ".cpp", ".hpp",
    ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".sql", ".sh",
}
DOC_EXTS = {".md", ".rst", ".txt", ".adoc"}
TEST_DIR_NAMES = {"test", "tests", "__tests__"}
CI_PREFIXES = (".github/workflows/", ".gitlab-ci", ".circleci/", ".travis.yml")
BUILD_NAMES = {
    "pyproject.toml", "requirements.txt", "setup.py", "setup.cfg",
    "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
    "makefile", "dockerfile", "pom.xml", "build.gradle", "cargo.toml",
    "go.mod", "cmakelists.txt",
}

_ZH_SUBJECTS = {
    "feat": "新增 {target} 功能",
    "fix": "修复 {target} 的问题",
    "docs": "更新 {target} 文档",
    "style": "调整 {target} 格式",
    "refactor": "重构 {target}",
    "perf": "优化 {target} 性能",
    "test": "更新 {target} 测试",
    "build": "更新 {target} 构建配置",
    "ci": "更新 {target} 流水线配置",
    "chore": "更新 {target}",
    "revert": "撤销 {target} 的改动",
}
_EN_SUBJECTS = {
    "feat": "add {target}",
    "fix": "fix {target}",
    "docs": "update {target} docs",
    "style": "reformat {target}",
    "refactor": "refactor {target}",
    "perf": "improve {target} performance",
    "test": "update {target} tests",
    "build": "update {target} build config",
    "ci": "update {target} CI config",
    "chore": "update {target}",
    "revert": "revert {target} changes",
}


def _norm(path: str) -> str:
    return path.replace("\\", "/")


def _is_test(path: str) -> bool:
    parts = _norm(path).lower().split("/")
    if any(part in TEST_DIR_NAMES for part in parts[:-1]):
        return True
    name = parts[-1]
    return name.startswith("test_") or name.endswith("_test.py") or ".test." in name or ".spec." in name


def _is_doc(path: str) -> bool:
    p = _norm(path).lower()
    _, ext = os.path.splitext(p)
    return ext in DOC_EXTS or p.startswith("docs/")


def _is_ci(path: str) -> bool:
    return _norm(path).lower().startswith(CI_PREFIXES)


def _is_build(path: str) -> bool:
    return _norm(path).lower().split("/")[-1] in BUILD_NAMES


def _is_source(path: str) -> bool:
    return os.path.splitext(_norm(path).lower())[1] in SOURCE_EXTS


def infer_type(files: list[FileChange]) -> str:
    """按固定规则推断提交类型，规则顺序与 docs/spec.md 的 F2 一致。"""
    if not files:
        return "chore"
    paths = [f.path for f in files]
    if all(_is_test(p) for p in paths):
        return "test"
    if all(_is_doc(p) for p in paths):
        return "docs"
    if all(_is_ci(p) for p in paths):
        return "ci"
    if all(_is_build(p) for p in paths):
        return "build"
    source_files = [f for f in files if _is_source(f.path) and not _is_test(f.path)]
    if any(f.status == "added" for f in source_files):
        return "feat"
    if source_files:
        return "fix"
    return "chore"


def infer_scope(files: list[FileChange]) -> str | None:
    """所有文件都在同一个顶层目录下时，用该目录名作为 scope；否则不写 scope。"""
    if not files:
        return None
    tops: set[str] = set()
    for f in files:
        p = _norm(f.path)
        if "/" not in p:
            return None
        tops.add(p.split("/", 1)[0])
    if len(tops) != 1:
        return None
    top = next(iter(tops))
    if top.lower() in {"docs", "tests", "test"}:
        return None
    if not top or not all(ch.isascii() and (ch.isalnum() or ch in "._-") for ch in top):
        return None
    return top


def _short_target(files: list[FileChange], sep: str = "、", max_len: int = 40) -> str:
    names: list[str] = []
    for f in files:
        base = _norm(f.path).split("/")[-1]
        if base not in names:
            names.append(base)
    if not names:
        return "代码"
    text = sep.join(names[:2])
    if len(names) > 2:
        suffix = f" 等 {len(names)} 个文件" if sep == "、" else f" (+{len(names) - 2} files)"
        text += suffix
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip("、，, ") + "…"
    return text


def build_message(summary: DiffSummary, lang: str = "zh") -> str:
    """根据 diff 摘要生成一条规范提交信息（不联网、结果可复现）。"""
    files = summary.files
    change_type = infer_type(files)
    scope = infer_scope(files)
    if lang == "en":
        templates, sep = _EN_SUBJECTS, ", "
    else:
        templates, sep = _ZH_SUBJECTS, "、"

    target = _short_target(files, sep=sep)
    prefix = f"{change_type}({scope}): " if scope else f"{change_type}: "
    subject = templates[change_type].format(target=target)

    budget = MAX_SUBJECT_LEN - len(prefix)
    if len(subject) > budget:
        subject = subject[: max(budget - 1, 1)].rstrip() + "…"

    message = prefix + subject
    try:
        return validate_message(message)
    except ValidationError:
        return f"{change_type}: 更新"