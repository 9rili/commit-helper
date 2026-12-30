"""validator 的测试：覆盖 F5 验收标准与边界情况。"""

from __future__ import annotations

import unittest

from commit_helper.validator import (
    MAX_SUBJECT_LEN,
    ValidationError,
    extract_first_message,
    validate_message,
)


class ValidateMessageTest(unittest.TestCase):
    def test_accepts_standard_messages(self):
        for msg in (
            "feat: 支持读取暂存区 diff",
            "fix(cli): 处理空 diff 的情况",
            "docs(spec): 补充验收标准",
            "feat!: 重写接口",
            "chore: 更新配置",
        ):
            self.assertEqual(validate_message(msg), msg)

    def test_trims_trailing_whitespace(self):
        raw = "  feat: 新增功能  \n\n正文第一行  \n"
        self.assertEqual(validate_message(raw), "feat: 新增功能\n\n正文第一行")

    def test_accepts_multiline_body(self):
        msg = "feat: 支持 --staged\n\n读取暂存区改动\n并补充测试"
        self.assertEqual(validate_message(msg), msg)

    def test_rejects_empty(self):
        for bad in ("", "   ", "\n\n"):
            with self.assertRaises(ValidationError, msg=repr(bad)):
                validate_message(bad)

    def test_rejects_bad_format(self):
        for bad in (
            "更新了代码",
            "feat 支持新功能",
            "feat：全角冒号",
            "feat:",
            "feat: ",
            ": 没有类型",
        ):
            with self.assertRaises(ValidationError, msg=bad):
                validate_message(bad)

    def test_rejects_unknown_or_uppercase_type(self):
        for bad in ("feature: 新增功能", "FEAT: 大写类型", "update: 更新"):
            with self.assertRaises(ValidationError, msg=bad):
                validate_message(bad)

    def test_subject_at_limit_is_accepted(self):
        prefix = "feat: "
        msg = prefix + "a" * (MAX_SUBJECT_LEN - len(prefix))
        self.assertEqual(len(msg), MAX_SUBJECT_LEN)
        self.assertEqual(validate_message(msg), msg)

    def test_subject_over_limit_is_rejected(self):
        prefix = "feat: "
        msg = prefix + "a" * (MAX_SUBJECT_LEN - len(prefix) + 1)
        with self.assertRaises(ValidationError):
            validate_message(msg)

    def test_total_length_over_limit_is_rejected(self):
        msg = "feat: 标题\n\n" + "x" * 1000
        with self.assertRaises(ValidationError):
            validate_message(msg)

    def test_scope_cannot_contain_space(self):
        with self.assertRaises(ValidationError):
            validate_message("feat(a b): 不支持带空格的 scope")


class ExtractFirstMessageTest(unittest.TestCase):
    def test_plain_text(self):
        self.assertEqual(extract_first_message("feat: 新增功能"), "feat: 新增功能")

    def test_code_fence_is_stripped(self):
        raw = "```\nfix: 修复空 diff 报错\n```"
        self.assertEqual(extract_first_message(raw), "fix: 修复空 diff 报错")

    def test_code_fence_with_language_and_body(self):
        raw = "```text\nfix: 修复问题\n\n补充了边界测试\n```"
        self.assertEqual(extract_first_message(raw), "fix: 修复问题\n\n补充了边界测试")

    def test_prefix_and_quotes_are_stripped(self):
        self.assertEqual(extract_first_message('提交信息："docs: 更新文档"'), "docs: 更新文档")
        self.assertEqual(extract_first_message("commit message: feat: 新功能"), "feat: 新功能")

    def test_empty_returns_empty(self):
        self.assertEqual(extract_first_message(""), "")
        self.assertEqual(extract_first_message("   "), "")


if __name__ == "__main__":
    unittest.main()