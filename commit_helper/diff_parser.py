"""解析 `git diff` 文本，提取文件级改动摘要。"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field


@dataclass
class FileChange:
    """单个文件的改动。status 取值：added / modified / deleted / renamed / binary。"""

    path: str
    status: str = "modified"
    additions: int = 0
    deletions: int = 0
    old_path: str | None = None


@dataclass
class DiffSummary:
    """整份 diff 的摘要。"""

    files: list[FileChange] = field(default_factory=list)

    @property
    def additions(self) -> int:
        return sum(f.additions for f in self.files)

    @property
    def deletions(self) -> int:
        return sum(f.deletions for f in self.files)

    @property
    def is_empty(self) -> bool:
        return not self.files


def _file_from_header(line: str) -> FileChange:
    """从 `diff --git a/x b/x` 这一行提取路径。"""
    rest = line[len("diff --git "):].strip()
    marker = " b/"
    idx = rest.find(marker)
    if idx == -1:
        return FileChange(path=rest)
    a_part = rest[:idx]
    b_part = rest[idx + 1:]
    new_path = b_part[2:] if b_part.startswith("b/") else b_part
    old_path = a_part[2:] if a_part.startswith("a/") else a_part
    return FileChange(path=new_path, old_path=old_path)


def parse_diff(text: str) -> DiffSummary:
    """把 `git diff` 的标准输出解析成 DiffSummary。无法识别的行会被忽略。"""
    if not text or not text.strip():
        return DiffSummary()
    text = text.lstrip("\ufeff")

    files: list[FileChange] = []
    current: FileChange | None = None
    in_hunk = False

    for line in text.splitlines():
        if line.startswith("diff --git "):
            current = _file_from_header(line)
            files.append(current)
            in_hunk = False
            continue
        if current is None:
            continue
        if line.startswith("new file mode"):
            current.status = "added"
        elif line.startswith("deleted file mode"):
            current.status = "deleted"
        elif line.startswith("rename from "):
            current.old_path = line[len("rename from "):].strip()
            current.status = "renamed"
        elif line.startswith("rename to "):
            current.path = line[len("rename to "):].strip()
            current.status = "renamed"
        elif line.startswith("Binary files ") and line.endswith(" differ"):
            current.status = "binary"
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk:
            # 文件头：index / --- a/x / +++ b/x / similarity index 等，直接跳过
            continue
        elif line.startswith("+"):
            current.additions += 1
        elif line.startswith("-"):
            current.deletions += 1

    return DiffSummary(files=files)


class GitError(RuntimeError):
    """调用 git 命令失败。"""


def get_diff_text(repo_dir: str = ".", staged: bool = False) -> str:
    """在 repo_dir 里运行 `git diff`（或 `--cached`），返回输出文本。"""
    cmd = ["git", "diff"]
    if staged:
        cmd.append("--cached")
    try:
        proc = subprocess.run(
            cmd,
            cwd=repo_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as exc:
        raise GitError("找不到 git 命令，请确认已安装 Git 并加入 PATH") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip() or f"退出码 {proc.returncode}"
        raise GitError(f"git diff 执行失败：{detail}")
    return proc.stdout