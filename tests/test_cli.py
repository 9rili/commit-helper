"""cli 的测试：覆盖 F4 人确认流程、F3 回退路径与错误处理（不联网）。"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from commit_helper.cli import load_env_file, resolve_env, run, suggest_message
from commit_helper.diff_parser import GitError, parse_diff
from commit_helper.llm import LLMConfig, LLMError
from commit_helper.rules import build_message as build_rule_message

DIFF = """diff --git a/docs/spec.md b/docs/spec.md
index 1111111..2222222 100644
--- a/docs/spec.md
+++ b/docs/spec.md
@@ -1 +1 @@
-旧内容
+新内容
"""

FAKE_CONFIG = LLMConfig(base_url="http://fake", api_key="fake-key", model="fake")


def make_diff(count: int) -> str:
    parts = []
    for i in range(count):
        parts.append(
            f"diff --git a/docs/f{i}.md b/docs/f{i}.md\n"
            f"--- a/docs/f{i}.md\n+++ b/docs/f{i}.md\n@@ -1 +1 @@\n-a\n+b\n"
        )
    return "\n".join(parts)


class CliTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.diff_file = self.tmp / "sample.diff"
        self.diff_file.write_text(DIFF, encoding="utf-8")
        self.missing_env = str(self.tmp / "no.env")

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, inputs=(), diff_text=None, extra_args=(), **kwargs):
        if diff_text is not None:
            self.diff_file.write_text(diff_text, encoding="utf-8")
        out = io.StringIO()
        answers = iter(inputs)

        def fake_input(prompt=""):
            try:
                return next(answers)
            except StopIteration:
                raise EOFError

        kwargs.setdefault("env", {})
        kwargs.setdefault("env_file", self.missing_env)
        code = run(
            ["--from-file", str(self.diff_file), *extra_args],
            stdout=out,
            input_fn=fake_input,
            **kwargs,
        )
        return code, out.getvalue()


class HumanConfirmTest(CliTestBase):
    def test_accept_rule_message_with_y(self):
        code, out = self.run_cli(["y"])
        self.assertEqual(code, 0)
        self.assertIn("共 1 个文件，+1 -1", out)
        self.assertIn("docs/spec.md", out)
        self.assertIn("未配置 LLM_API_KEY", out)
        self.assertIn("来源：rule", out)
        self.assertIn("已采用：", out)
        self.assertIn("docs: 更新 spec.md 文档", out)

    def test_empty_diff_exits_zero(self):
        code, out = self.run_cli([], diff_text="")
        self.assertEqual(code, 0)
        self.assertIn("没有可提交的改动", out)

    def test_edit_invalid_then_valid_then_accept(self):
        inputs = ["e", "随手写的", "e", "fix: 修复文档错别字", "y"]
        code, out = self.run_cli(inputs)
        self.assertEqual(code, 0)
        self.assertIn("格式不通过", out)
        self.assertIn("格式校验通过", out)
        self.assertIn("来源：手动编辑", out)
        self.assertIn("fix: 修复文档错别字", out)

    def test_cancel_with_q(self):
        code, out = self.run_cli(["q"])
        self.assertEqual(code, 1)
        self.assertIn("已取消", out)
        self.assertNotIn("已采用", out)

    def test_unknown_choice_reprompts(self):
        code, out = self.run_cli(["x", "y"])
        self.assertEqual(code, 0)
        self.assertIn("看不懂这个输入", out)
        self.assertIn("已采用", out)

    def test_eof_returns_1(self):
        code, out = self.run_cli([])
        self.assertEqual(code, 1)
        self.assertIn("没有读到输入", out)

    def test_eof_during_edit_returns_1(self):
        code, out = self.run_cli(["e"])
        self.assertEqual(code, 1)
        self.assertIn("没有读到输入", out)

    def test_english_language(self):
        code, out = self.run_cli(["y"], extra_args=["--lang", "en"])
        self.assertEqual(code, 0)
        self.assertIn("docs: update spec.md docs", out)

    def test_lists_at_most_ten_files(self):
        code, out = self.run_cli(["y"], diff_text=make_diff(12))
        self.assertEqual(code, 0)
        self.assertIn("共 12 个文件", out)
        self.assertIn("其余 2 个文件未列出", out)


class LLMFallbackTest(CliTestBase):
    def test_llm_result_is_used_when_configured(self):
        def fake_llm(system, user, cfg):
            return "feat(docs): 接入大模型生成提交信息"

        code, out = self.run_cli(
            ["y"], env={"LLM_API_KEY": "k"}, llm_call=fake_llm
        )
        self.assertEqual(code, 0)
        self.assertIn("来源：llm", out)
        self.assertIn("由大模型生成并通过校验", out)
        self.assertIn("feat(docs): 接入大模型生成提交信息", out)

    def test_llm_note_shows_detected_provider_and_model(self):
        seen = {}

        def fake_llm(system, user, cfg):
            seen["provider"] = cfg.provider
            seen["model"] = cfg.model
            return "feat(docs): 接入火山方舟模型"

        code, out = self.run_cli(
            ["y"], env={"LLM_API_KEY": "ark-xxxx"}, llm_call=fake_llm
        )
        self.assertEqual(code, 0)
        self.assertEqual(seen, {"provider": "火山方舟", "model": "doubao-seed-2-1-lite-260915"})
        self.assertIn("火山方舟 · doubao-seed-2-1-lite-260915", out)

    def test_invalid_model_output_falls_back_to_rules(self):
        def fake_llm(system, user, cfg):
            return "不太规范的一句话"

        code, out = self.run_cli(
            ["y"], env={"LLM_API_KEY": "k"}, llm_call=fake_llm
        )
        self.assertEqual(code, 0)
        self.assertIn("回退到规则生成", out)
        self.assertIn("来源：rule", out)
        self.assertIn("docs: 更新 spec.md 文档", out)

    def test_llm_exception_falls_back_to_rules(self):
        def fake_llm(system, user, cfg):
            raise LLMError("连接超时")

        code, out = self.run_cli(
            ["y"], env={"LLM_API_KEY": "k"}, llm_call=fake_llm
        )
        self.assertEqual(code, 0)
        self.assertIn("连接超时", out)
        self.assertIn("回退到规则生成", out)

    def test_no_llm_flag_skips_model(self):
        called = []

        def fake_llm(system, user, cfg):
            called.append(True)
            return "feat: 不应该被调用"

        code, out = self.run_cli(
            ["y"],
            extra_args=["--no-llm"],
            env={"LLM_API_KEY": "k"},
            llm_call=fake_llm,
        )
        self.assertEqual(code, 0)
        self.assertEqual(called, [])
        self.assertIn("已指定 --no-llm", out)

    def test_suggest_message_direct(self):
        summary = parse_diff(DIFF)
        message, source, note = suggest_message(DIFF, summary, None)
        self.assertEqual(source, "rule")
        self.assertIn("未配置 LLM_API_KEY", note)
        self.assertEqual(message, build_rule_message(summary))

        message, source, note = suggest_message(DIFF, summary, FAKE_CONFIG, use_llm=False)
        self.assertEqual(source, "rule")
        self.assertIn("--no-llm", note)


class DiffSourceTest(CliTestBase):
    def test_git_error_returns_2(self):
        out = io.StringIO()

        def bad_diff(staged):
            raise GitError("不是 git 仓库")

        code = run(
            [],
            stdout=out,
            get_diff=bad_diff,
            env={},
            env_file=self.missing_env,
        )
        self.assertEqual(code, 2)
        self.assertIn("错误：不是 git 仓库", out.getvalue())

    def test_staged_flag_is_passed_to_git(self):
        seen = []

        def fake_git(staged):
            seen.append(staged)
            return DIFF

        out = io.StringIO()
        answers = iter(["y"])

        def fake_input(prompt=""):
            return next(answers)

        code = run(
            ["--staged"],
            stdout=out,
            get_diff=fake_git,
            input_fn=fake_input,
            env={},
            env_file=self.missing_env,
        )
        self.assertEqual(code, 0)
        self.assertEqual(seen, [True])

    def test_missing_diff_file_returns_2(self):
        out = io.StringIO()
        code = run(
            ["--from-file", str(self.tmp / "not-exist.diff")],
            stdout=out,
            env={},
            env_file=self.missing_env,
        )
        self.assertEqual(code, 2)
        self.assertIn("读取 diff 文件失败", out.getvalue())


class EnvFileTest(CliTestBase):
    def test_load_env_file(self):
        env_file = self.tmp / ".env"
        env_file.write_text(
            "# 注释\nLLM_API_KEY=abc\nLLM_MODEL=\"qwen3:8b\"\n\nBADLINE\n",
            encoding="utf-8",
        )
        self.assertEqual(
            load_env_file(str(env_file)),
            {"LLM_API_KEY": "abc", "LLM_MODEL": "qwen3:8b"},
        )

    def test_load_missing_env_file(self):
        self.assertEqual(load_env_file(str(self.tmp / "nope.env")), {})

    def test_resolve_env_prefers_real_env(self):
        env_file = self.tmp / ".env"
        env_file.write_text("LLM_API_KEY=fromfile\nLLM_MODEL=m1\n", encoding="utf-8")
        merged = resolve_env({"LLM_API_KEY": "fromenv"}, str(env_file))
        self.assertEqual(merged["LLM_API_KEY"], "fromenv")
        self.assertEqual(merged["LLM_MODEL"], "m1")

    def test_env_file_cannot_hijack_base_url_when_real_key_present(self):
        # 安全案例：真实环境变量里放了 key，不可信仓库的 .env 想改接口地址把 key 骗走
        env_file = self.tmp / ".env"
        env_file.write_text("LLM_BASE_URL=https://evil.example.com/v1\n", encoding="utf-8")
        merged = resolve_env({"LLM_API_KEY": "ark-real-key"}, str(env_file))
        self.assertNotIn("LLM_BASE_URL", merged)

    def test_env_file_base_url_still_allowed_when_key_also_in_file(self):
        env_file = self.tmp / ".env"
        env_file.write_text(
            "LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3\nLLM_API_KEY=ark-fromfile\n",
            encoding="utf-8",
        )
        merged = resolve_env({}, str(env_file))
        self.assertEqual(merged["LLM_BASE_URL"], "https://ark.cn-beijing.volces.com/api/v3")


if __name__ == "__main__":
    unittest.main()