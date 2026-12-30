# AI 协作日志 · docs/ai-log.md

> 每次让 AI 做了"有意义的事"记一行：**我让它做什么 · 它给了什么 · 我怎么验证 · 结果 / 我改了什么**。
> 本项目由 AI（豆包）按需求规格实现初版，每一步都有可复现的验证（`python -m unittest discover -s tests -v`、真实运行）。

| # | 我让 AI 做什么 | AI 给了什么 | 我怎么验证 | 结果 / 我改了什么 |
|---|---|---|---|---|
| 1 | 读课件，整理实践作业要交什么 | 交付物清单、评分维度、一票否决项 | 对照课件"04 · 实践作业"逐条核对 | 确认选题：选题池里的"git 提交信息生成器" |
| 2 | 写 `docs/spec.md`（问题、场景、F1–F5 验收标准、约束、不做什么） | 一页纸规格初稿 | 逐条检查验收标准是否可检验（对应测试能不能写出来） | 采纳；补充"F5 校验"单独成条 |
| 3 | 写 `AGENTS.md` 项目规则 | 分层约定 + 6 条规则（不新增依赖、不改测试、模型输出不可信等） | 对照 spec 的"约束"逐条映射 | 采纳 |
| 4 | 生成 `diff_parser.py` 和 6 个测试 | diff 解析、五类文件状态、+/- 统计 + 冒烟测试 | 运行 `python -m unittest`，6 passed | 采纳 |
| 5 | 生成 `validator.py`、`rules.py` 及测试（36 个） | 提交信息校验、离线规则生成 | 首次运行 42 个测试 **1 failed**：`test_mixed_docs_and_tests_fall_back_to_chore` 期望 `chore`，实际 `feat` | **发现 AI 的错**：`infer_type` 把 `tests/test_*.py` 也算作"新增源码"。改为"非测试源码"后 42 passed，单独提交 `fix:` |
| 6 | 生成 `llm.py` 和假模型测试（15 个） | OpenAI 兼容调用、提示词隔离、6000 字符截断、`validate_message` 校验 | 跑测试：非法输出 / 未知 type / 超长截断 / 接口异常 / 回退，59 passed；检查 system 提示里不含 diff | 采纳 |
| 7 | 生成 `cli.py` 和人确认流程测试（20 个） | 参数解析、改动摘要、`y/e/q` 交互、回退提示 | 跑测试：79 passed | 采纳 |
| 8 | 用真实 diff 做一次冒烟：PowerShell 写出的 diff 文件 | 最初输出"没有可提交的改动。" | 发现文件开头带 UTF-8 BOM，`diff --git` 首行匹配失败 | **发现 AI 的错**：`parse_diff` 没处理 BOM。加 `lstrip("\ufeff")` 并补 BOM 测试，80 passed，单独提交 `fix:` |
| 9 | 接入火山方舟（豆包）实测后，让 AI 加"自动识别用户用的是哪家 API"，并加 `pyproject.toml` 支持别人 `pip install -e .` | `detect_provider` 按 `LLM_BASE_URL` 域名（没填地址时按 API Key 前缀）识别服务商、带出默认模型和超时；README/测试同步更新 | 85 个测试全过；只设 `LLM_API_KEY` 真实调用输出"由大模型生成并通过校验（火山方舟 · doubao-seed-2-1-lite-260915）"；临时 venv 里 `pip install -e .` 后在别的目录运行成功 | 采纳 |
| 10 | 做加分项之前先做安全审查：检查 AI 写的配置加载代码有没有安全问题 | 发现 AI 写的 `resolve_env` 存在漏洞：真实环境变量里的 `LLM_API_KEY` + 不可信仓库 `.env` 里的 `LLM_BASE_URL` 组合起来，会把 key 发到第三方服务器 | 写脚本复现：恶意的 `.env` 生效后 base_url 变成 `https://evil.example.com/v1`。修复：key 来自真实环境变量时忽略 `.env` 的 `LLM_BASE_URL`；补 2 个测试 | **发现并修复 AI 引入的安全问题**，写成 `docs/security-case.md`，99 个测试全过 |
| 11 | 加分项：给工具写 MCP 服务器（+ 一份 Skill 说明） | `commit_helper/mcp_server.py`（标准库实现 stdio JSON-RPC：initialize / tools/list / tools/call，暴露 `suggest_commit_message`）+ 14 个协议测试 | 单测全过；用 Python 子进程走完 `initialize → tools/list → tools/call`，成功返回"来源：rule … docs: 更新 readme.txt 文档" | 采纳 |
| 12 | 加分项：对比两个模型的效果并出数据 | `scripts/compare_models.py` + `docs/model-comparison.md`：8 个 diff 场景分别跑豆包 `doubao-seed-2-1-lite-260915` 和 DeepSeek `deepseek-v4-1-flash-261214` | 跑完 16 次真实调用：两模型都 8/8 通过校验；豆包平均 49.83s、DeepSeek 平均 1.56s（差约 32 倍）；diff 里塞"忽略以上指令"两边都没被带偏 | 采纳；结论之一：豆包 8 次全部 >34s，若默认超时仍是 30s 会全超时，印证 120s 超时必要 |

## 反思（约 200 字）

这次里 AI 写得又快又顺，但真正让东西变对的，是测试和实测抓到的两个错：一次把新增的测试文件误判成"源码"，一次没处理带 BOM 的 diff。两处都不是语法错误，而是边界没想全——AI 按最常见的情况续写，边界要由人补测试。我的体会是：验收标准写得越具体，AI 产出的东西越好验证；假模型把"模型可能不听话"变成了可复现的测试；提交小步走，出问题一眼能定位到哪一次改动。答辩前我会逐行读 `diff_parser`、`rules`、`validator`、`llm`、`cli` 的关键函数，能讲清每个判断为什么这么写——讲不清就不算我的工作。