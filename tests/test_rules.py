"""rules 的测试：覆盖 F2 的规则与边界。"""

from __future__ import annotations

import unittest

from commit_helper.diff_parser import DiffSummary, FileChange
from commit_helper.rules import build_message, infer_scope, infer_type
from commit_helper.validator import MAX_SUBJECT_LEN, validate_message


def make_summary(*pairs: tuple[str, str]) -> DiffSummary:
    return DiffSummary([FileChange(path=p, status=s) for p, s in pairs])


class InferTypeTest(unittest.TestCase):
    def test_all_tests_is_test(self):
        s = make_summary(("tests/test_cli.py", "added"), ("tests/test_rules.py", "modified"))
        self.assertEqual(infer_type(s.files), "test")

    def test_all_docs_is_docs(self):
        s = make_summary(("docs/spec.md", "modified"), ("README.md", "modified"))
        self.assertEqual(infer_type(s.files), "docs")

    def test_all_ci_is_ci(self):
        s = make_summary((".github/workflows/ci.yml", "modified"))
        self.assertEqual(infer_type(s.files), "ci")

    def test_all_build_is_build(self):
        s = make_summary(("requirements.txt", "modified"), ("pyproject.toml", "modified"))
        self.assertEqual(infer_type(s.files), "build")

    def test_new_source_file_is_feat(self):
        s = make_summary(("commit_helper/llm.py", "added"))
        self.assertEqual(infer_type(s.files), "feat")

    def test_modified_source_is_fix(self):
        s = make_summary(("commit_helper/cli.py", "modified"))
        self.assertEqual(infer_type(s.files), "fix")

    def test_new_source_with_docs_is_feat(self):
        s = make_summary(("docs/spec.md", "modified"), ("commit_helper/cli.py", "added"))
        self.assertEqual(infer_type(s.files), "feat")

    def test_unknown_files_fall_back_to_chore(self):
        s = make_summary(("assets/logo.png", "binary"))
        self.assertEqual(infer_type(s.files), "chore")

    def test_mixed_docs_and_tests_fall_back_to_chore(self):
        s = make_summary(("docs/spec.md", "modified"), ("tests/test_cli.py", "added"))
        self.assertEqual(infer_type(s.files), "chore")

    def test_empty_is_chore(self):
        self.assertEqual(infer_type([]), "chore")


class InferScopeTest(unittest.TestCase):
    def test_single_top_dir_gives_scope(self):
        s = make_summary(("commit_helper/cli.py", "added"), ("commit_helper/rules.py", "modified"))
        self.assertEqual(infer_scope(s.files), "commit_helper")

    def test_two_top_dirs_gives_no_scope(self):
        s = make_summary(("commit_helper/cli.py", "modified"), ("tests/test_cli.py", "added"))
        self.assertIsNone(infer_scope(s.files))

    def test_root_file_gives_no_scope(self):
        s = make_summary(("README.md", "modified"))
        self.assertIsNone(infer_scope(s.files))

    def test_docs_and_tests_dirs_give_no_scope(self):
        self.assertIsNone(infer_scope(make_summary(("docs/spec.md", "modified")).files))
        self.assertIsNone(infer_scope(make_summary(("tests/test_cli.py", "added")).files))

    def test_empty_gives_no_scope(self):
        self.assertIsNone(infer_scope([]))


class BuildMessageTest(unittest.TestCase):
    def test_docs_message(self):
        s = make_summary(("docs/spec.md", "modified"), ("README.md", "modified"))
        msg = build_message(s)
        self.assertTrue(msg.startswith("docs: "), msg)
        self.assertEqual(validate_message(msg), msg)

    def test_feat_with_scope_and_target(self):
        s = make_summary(("commit_helper/cli.py", "added"))
        msg = build_message(s)
        self.assertTrue(msg.startswith("feat(commit_helper): "), msg)
        self.assertIn("cli.py", msg)
        self.assertEqual(validate_message(msg), msg)

    def test_english_message(self):
        s = make_summary(("docs/spec.md", "modified"))
        msg = build_message(s, lang="en")
        self.assertTrue(msg.startswith("docs: "), msg)
        self.assertIn("spec.md", msg)
        self.assertEqual(validate_message(msg), msg)

    def test_more_than_two_files_mentions_count(self):
        s = make_summary(
            ("docs/a.md", "modified"),
            ("docs/b.md", "modified"),
            ("docs/c.md", "modified"),
        )
        msg = build_message(s)
        self.assertIn("3 个文件", msg)

    def test_long_target_is_truncated_to_subject_limit(self):
        files = [
            ("commit_helper/" + "very_long_module_name_" + str(i) * 8 + ".py", "added")
            for i in range(1, 5)
        ]
        s = DiffSummary([FileChange(path=p, status=st) for p, st in files])
        msg = build_message(s)
        first_line = msg.splitlines()[0]
        self.assertLessEqual(len(first_line), MAX_SUBJECT_LEN)
        self.assertEqual(validate_message(msg), msg)

    def test_output_is_reproducible(self):
        s = make_summary(("commit_helper/rules.py", "modified"))
        self.assertEqual(build_message(s), build_message(s))


if __name__ == "__main__":
    unittest.main()