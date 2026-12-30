"""diff_parser 的测试：覆盖 F1 验收标准与边界情况。"""

from __future__ import annotations

import unittest

from commit_helper.diff_parser import DiffSummary, parse_diff

SAMPLE_DIFF = """diff --git a/commit_helper/diff_parser.py b/commit_helper/diff_parser.py
index 1111111..2222222 100644
--- a/commit_helper/diff_parser.py
+++ b/commit_helper/diff_parser.py
@@ -1,3 +1,4 @@
 line one
-old line
+new line
+extra line
 end
diff --git a/docs/new.md b/docs/new.md
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/docs/new.md
@@ -0,0 +1,2 @@
+# 标题
+正文
diff --git a/old.txt b/old.txt
deleted file mode 100644
index 4444444..0000000
--- a/old.txt
+++ /dev/null
@@ -1,2 +0,0 @@
-b1
-b2
diff --git a/old_name.py b/new_name.py
similarity index 100%
rename from old_name.py
rename to new_name.py
diff --git a/logo.png b/logo.png
index 5555555..6666666 100644
Binary files a/logo.png and b/logo.png differ
"""


class ParseDiffTest(unittest.TestCase):
    def test_parses_all_file_statuses_and_counts(self):
        summary = parse_diff(SAMPLE_DIFF)
        self.assertEqual(len(summary.files), 5)

        modified = summary.files[0]
        self.assertEqual(modified.path, "commit_helper/diff_parser.py")
        self.assertEqual(modified.status, "modified")
        self.assertEqual((modified.additions, modified.deletions), (2, 1))

        added = summary.files[1]
        self.assertEqual(added.path, "docs/new.md")
        self.assertEqual(added.status, "added")
        self.assertEqual((added.additions, added.deletions), (2, 0))

        deleted = summary.files[2]
        self.assertEqual(deleted.path, "old.txt")
        self.assertEqual(deleted.status, "deleted")
        self.assertEqual((deleted.additions, deleted.deletions), (0, 2))

        renamed = summary.files[3]
        self.assertEqual(renamed.status, "renamed")
        self.assertEqual(renamed.path, "new_name.py")
        self.assertEqual(renamed.old_path, "old_name.py")

        binary = summary.files[4]
        self.assertEqual(binary.status, "binary")
        self.assertEqual(binary.path, "logo.png")
        self.assertEqual((binary.additions, binary.deletions), (0, 0))

    def test_totals(self):
        summary = parse_diff(SAMPLE_DIFF)
        self.assertEqual(summary.additions, 4)
        self.assertEqual(summary.deletions, 3)

    def test_empty_and_blank_diff(self):
        self.assertTrue(parse_diff("").is_empty)
        self.assertTrue(parse_diff("   \n\n  ").is_empty)

    def test_content_lines_looking_like_headers_inside_hunk(self):
        diff = """diff --git a/a.txt b/a.txt
--- a/a.txt
+++ b/a.txt
@@ -1 +1,2 @@
 keep
+++ added content
--- removed content
"""
        summary = parse_diff(diff)
        self.assertEqual(len(summary.files), 1)
        self.assertEqual(summary.files[0].additions, 1)
        self.assertEqual(summary.files[0].deletions, 1)

    def test_path_with_spaces(self):
        diff = """diff --git a/my file.txt b/my file.txt
--- a/my file.txt
+++ b/my file.txt
@@ -1 +1 @@
-old
+new
"""
        summary = parse_diff(diff)
        self.assertEqual(summary.files[0].path, "my file.txt")
        self.assertEqual(summary.files[0].additions, 1)
        self.assertEqual(summary.files[0].deletions, 1)

    def test_unrecognized_text_before_first_header_is_ignored(self):
        summary = parse_diff("not a real diff\njust text\n")
        self.assertIsInstance(summary, DiffSummary)
        self.assertTrue(summary.is_empty)

    def test_diff_with_bom_is_parsed(self):
        summary = parse_diff("\ufeff" + SAMPLE_DIFF)
        self.assertEqual(len(summary.files), 5)
        self.assertEqual(summary.additions, 4)
        self.assertEqual(summary.deletions, 3)


if __name__ == "__main__":
    unittest.main()