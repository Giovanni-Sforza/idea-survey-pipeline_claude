# Claude Code Migration Plan

本文件规划如何将当前基于 Kimi CLI 的 Idea Survey Pipeline 迁移为 Claude Code 原生项目，同时保留项目最核心的能力：多 subagent 并行、逐篇论文隔离深读、`paper_card.json` 渐进式披露、证据链可追踪，以及通过 cc-switch 继承不同模型供应商。

## 1. 背景与目标

当前项目源自 ARIS 的研究工作流思想，但已经发展成面向学术文献调研与研究想法验证的独立 pipeline。现有实现依赖 Kimi CLI 的 project skills、`Agent` 调度、`run_in_background`、`TaskList` / `TaskOutput` / `TaskStop` 等接口。迁移目标不是重写 pipeline，而是把接口层从 Kimi CLI 迁到 Claude Code 原生约定。

核心目标：

- 让四个主线 survey skill 以 Claude Code project skills 形式运行。
- 保持主 agent 只做编排，不直接读论文、不直接写综合判断。
- 保持 `paper-analyzer` 多路并行深读论文的能力。
- 保持每篇论文独立 workspace、独立 deep analysis、独立 `paper_card.json`。
- 通过 `model: inherit` 兼容 cc-switch 当前选择的模型。
- 对多模态能力做显式 fallback，避免把 Kimi 的视觉能力默认假设为所有 provider 都有。

非目标：

- 第一阶段不迁移全部 8 个 skill。
- 第一阶段不重构所有长 `SKILL.md`。
- 第一阶段不改动 Python 工具链的核心逻辑，除非 Claude Code 调用方式必须调整。
- 不在仓库里写死 API key、base URL 或具体 provider。

## 2. 核心迁移范围

优先迁移四个核心 skill：

| Skill | Stage | 作用 | 输入 |
|---|---:|---|---|
| `idea-landscape` | 1 | 将模糊灵感拆成假设、搜索文献、识别技术路线和空白 | 模糊想法或方向 |
| `idea-novelty` | 2 | 抽取 claim，搜索竞争工作，逐 claim 做 novelty assessment | 更具体的研究方向 |
| `idea-feasibility` | 3 | 检验关键假设，找支持/反驳证据，给出 MVP 实验建议 | 通过 novelty 检查的方向 |
| `research-proposal` | 4 | 读取前三阶段报告作为 ground truth，生成 10-20 页 LaTeX proposal | 完成的三阶段 survey |

第一版 MVP 只迁 `idea-landscape` 及其必要 subagents；确认并行、文件输出和 `paper_card.json` 链路稳定后，再迁另外三个。

## 3. 目标目录结构

Claude Code 原生目录建议如下：

```text
.claude/
  agents/
    paper-analyzer.md
    paper-editor.md
  skills/
    idea-landscape/
      SKILL.md
    idea-novelty/
      SKILL.md
    idea-feasibility/
      SKILL.md
    research-proposal/
      SKILL.md
    shared-references/
      output-language.md
      citation-discipline.md
      writing-principles.md
      survey-fanout-protocol.md
      paper-card-contract.md
CLAUDE.md
```

保留旧目录一段时间作为对照：

```text
.kimi/
  skills/
agents/
  aris-kimi.md
  aris-kimi.yaml
  subagents/
```

迁移期间不要删除旧实现。Claude Code 版本跑通并通过 smoke test 后，再考虑标记 Kimi 实现为 legacy。

## 4. Claude Code 接口映射

### 4.1 Skill 调用

Kimi 调用：

```text
/skill:idea-landscape "..." — deep-analyze-max: 3 — loop: false
```

Claude Code 调用：

```text
/idea-landscape "..." — deep-analyze-max: 3 — loop: false
```

四个核心 skill 建议在 frontmatter 中加入：

```yaml
---
name: idea-landscape
description: Map a fuzzy research inspiration onto the literature landscape...
argument-hint: [fuzzy-research-inspiration]
disable-model-invocation: true
allowed-tools: Agent, Bash(*), Read(*), Write(*), Edit(*), Glob(*), Grep(*)
---
```

说明：

- 不要在四个核心 survey skill 上设置 `disable-model-invocation: true`。在 Claude Code 2.1.193 实测中，这会导致显式 `/idea-landscape` 也无法通过 Skill tool 正常调用。
- `allowed-tools`：只作为预批准工具，不是工具限制。实际纪律仍由 skill 和 `CLAUDE.md` 约束。
- `Agent` 只应授予真正需要 fan-out 的 skill。

### 4.2 Subagent 文件

Kimi 使用 `agents/aris-kimi.yaml` 注册 subagent。Claude Code 应改为 `.claude/agents/*.md`。

`paper-analyzer` 建议形态：

```yaml
---
name: paper-analyzer
description: Deep, figure-driven academic paper analyst. Use for one-paper isolated deep analysis, vision manifest extraction, and paper-card distillation.
tools: Read, Write, Glob, Grep, Bash
model: inherit
background: true
maxTurns: 80
---
```

`paper-editor` 建议形态：

```yaml
---
name: paper-editor
description: Academic research synthesis and proposal-writing worker. Use for search synthesis, report writing, proposal drafting, and audit tasks that must stay outside the main agent context.
tools: Read, Write, Glob, Grep, Bash
model: inherit
background: true
maxTurns: 80
---
```

说明：

- `model: inherit` 让 subagent 继承 cc-switch 当前选择的模型。
- 如果后续确定某个 provider 的视觉模型稳定，可以为 `paper-analyzer` 单独指定模型；但默认不要写死。
- 当前项目核心 survey pipeline 实际主要依赖 `paper-analyzer` 和 `paper-editor` 两类 subagent，其他 reviewer/examiner 可后置迁移。

### 4.3 工具名与行为映射

| Kimi 写法 | Claude Code 迁移写法 | 备注 |
|---|---|---|
| `ReadFile` | `Read` | 同时更新提示词中的工具名 |
| `ReadMediaFile` | Claude Code 图片读取能力 / `Read` 图片路径 / 视觉模型能力 | 需要 smoke test 验证 provider 是否支持 |
| `Shell` | `Bash` | Python 工具仍通过 shell 调用 |
| `Glob:` | `Glob` | 更新提示词示例 |
| `Grep(...)` | `Grep` 或 `rg` shell 命令 | 主 agent 做机械检查时优先 `rg` |
| `subagent_type` | Claude Code named agent | 例如 `paper-analyzer` |
| `run_in_background: true` | `background: true` + 明确要求 background | 不依赖版本默认行为 |
| `TaskList` / `TaskOutput` / `TaskStop` | Claude background subagent 状态与结果回收语义 | 具体命令文案需按 Claude Code 实测微调 |

实测补充（Claude Code 2.1.193 + `claude -p`）：即使 prompt 要求 foreground，`Agent` 仍可能异步启动；随后在 print mode 中尝试加载后台任务查询工具会触发 API 400。因此端到端并行 smoke 不应使用 `claude -p`，而应使用普通 interactive Claude Code session；`claude -p` 只保留为 stream-json 诊断入口。

## 5. Fan-out 协议

迁移成败的关键不是目录名，而是 fan-out 纪律。建议新增 `.claude/skills/shared-references/survey-fanout-protocol.md`，并在四个核心 skill 中引用。

核心规则：

1. Fan out 的对象是独立 shard，不是最终 verdict。
2. `paper-analyzer` 每次只处理一篇论文或一个 vision manifest。
3. 每个 subagent 只能写自己的目标输出路径。
4. 主 agent 只能做排队、限流、重试、文件存在性检查、JSON 解析检查。
5. 主 agent 不读 `deep_analysis.md`，不读图片，不直接分析 paper。
6. 所有可供主 agent 汇总的信息必须通过 `paper_card.json` 或小型结构化 JSON 暴露。
7. report writer 可以读 synthesis 和 paper cards；需要引用深层证据时，只能窄范围读取被明确指向的原始证据位置。
8. 最终判断由单一 synthesis/report 步骤完成，不能让多个 deep-reader shard 各自给最终结论。

前三个 survey skill 的共享并发规则：

```text
DEEP_ANALYZE_CONCURRENCY = 4
VISION_PARSE_CONCURRENCY = 4
SUBAGENT_TIMEOUT = 3600
```

任何迁移都不能把这些 cap 隐式放宽。

## 6. 四个核心 skill 的迁移设计

### 6.1 `idea-landscape`

第一阶段 MVP 迁移对象。

必须保留的阶段：

1. Search subagent：多维检索文献元数据。
2. Synthesis subagent：识别路线、gap、selected papers。
3. Download-preparer subagent：准备 source / manifest / status。
4. Optional vision manifest：PDF-only 情况下用 vision 路径提取 figures/tables/equations。
5. Deep analysis fan-out：并行 `paper-analyzer`，最多 4 个。
6. Paper card distillation：每篇 deep analysis 生成 `paper_card.json`。
7. Optional loop expansion：citation graph + term refinement。
8. Report writer：只读 synthesis 和 paper cards，生成 `landscape-report.md`。

MVP 暂时可关闭：

```text
loop: false
pdf-parser: legacy 或 tex-only: true
deep-analyze-max: 1-2
```

### 6.2 `idea-novelty`

在 `idea-landscape` 跑通后迁移。

与 Stage 1 共享的机制：

- source preparation
- vision manifest
- deep analysis fan-out
- paper card distillation
- loop expansion
- report writer

差异点：

- search 以 claim-by-claim competition 为中心。
- synthesis 输出必须突出 closest prior work、claim delta、done / not-done / partially-done。
- final report 是 novelty verdict，但 verdict 只能由 synthesis/report 阶段给出，不能由 deep-reader shard 分散给出。

### 6.3 `idea-feasibility`

在 `idea-novelty` 之后迁移。

差异点：

- search 以关键假设、支持证据、反驳证据、MVP 可行性为中心。
- loop expansion 需要支持 gap-driven / contradiction-driven 检索。
- final report 必须区分：已被支持、证据不足、存在反证、可用 MVP 验证。

### 6.4 `research-proposal`

Stage 4 是 compiler，不是普通 survey。

必须保留的原则：

- 主 agent 不读三个上游 report 正文。
- 子 agent A 读取上游 reports，抽取 `upstream_metadata.json`。
- 子 agent B 建立 paper / figure index。
- 子 agent C 找 supporting literature。
- 主 agent 通过 `tools/bibtex_fetch.py` 获取 BibTeX，不手写条目。
- 子 agent D 写 proposal body。
- 子 agent E 做 rigor audit。
- 子 agent F 做 language audit。
- 主 agent 最后只做 LaTeX assemble、compile、citation verification、placeholder check。

迁移后 `research-proposal` 仍可只用 `paper-editor` subagent，通过 prompt 区分任务角色。

## 7. 多模态策略

Kimi 的一个现实优势是低成本多模态。迁移到 Claude Code + cc-switch 后，不能默认所有模型都有稳定图像能力。

建议策略：

1. 默认 smoke test 使用 `tex-only: true`，先验证文本链路。
2. 第二轮测试 `pdf-parser: legacy`，验证无视觉 fallback。
3. 第三轮测试 `pdf-parser: vision`，使用明确支持图像输入的 provider/model。
4. 如果 vision 调用失败，subagent 必须降级为 text/table/equation analysis，并在 `deep_analysis.md` 中标明 visual analysis incomplete。
5. `paper_card.json` 必须记录视觉分析是否完整，避免后续报告把不完整视觉证据当成强证据。

## 8. 实施阶段

### Phase 0：准备与冻结

- 记录当前 `claude --version`。
- 保留 `.kimi/` 和 `agents/` 原始实现。
- 新增 `CLAUDE.md`，写项目级 orchestrate-only 规则。
- 新增 `.claude/agents/paper-analyzer.md` 和 `.claude/agents/paper-editor.md`。
- 复制必要 shared references 到 `.claude/skills/shared-references/`。

验收：

- `claude` 能在项目中看到两个 local agents。
- `/skills` 能看到迁入的 project skill。

### Phase 1：`idea-landscape` MVP

- 复制 `.kimi/skills/idea-landscape/SKILL.md` 到 `.claude/skills/idea-landscape/SKILL.md`。
- 替换调用示例：`/skill:idea-landscape` -> `/idea-landscape`。
- 替换工具名：`ReadFile` -> `Read`，`Shell` -> `Bash`。
- 替换 Agent 调度描述：`subagent_type` -> named subagent。
- 把 polling 协议改写为 Claude Code background subagent 协议。
- 引用 `survey-fanout-protocol.md`。

Smoke test：

```text
/idea-landscape "test topic" — deep-analyze-max: 1 — loop: false — tex-only: true — language: zh
```

验收：

- 生成 `idea-survey/landscape-report.md`。
- 至少一个 `literature-deep/paper_*/deep_analysis.md` 存在。
- 对应 `paper_card.json` 存在且 JSON parse 通过。
- 主 agent 未读取 `deep_analysis.md` 正文。

### Phase 2：Stage 2/3 同构迁移

- 迁移 `idea-novelty`。
- 迁移 `idea-feasibility`。
- 抽出三者共享的 repeated protocol 到 shared references，减少三份长文档手工漂移。

验收：

```text
/idea-novelty "..." — deep-analyze-max: 1 — loop: false — tex-only: true
/idea-feasibility "..." — deep-analyze-max: 1 — loop: false — tex-only: true
```

每个 stage 都应产出对应 report 和 paper cards。

### Phase 3：`research-proposal`

- 迁移 `research-proposal`。
- 保留 proposal 编译、BibTeX、citation verification 规则。
- 用 `compile: false` 做第一轮测试，避免 LaTeX 环境干扰接口迁移。

Smoke test：

```text
/research-proposal "test proposal" — literature-dir: idea-survey/ — language: zh — compile: false
```

验收：

- `proposal/main.tex` 存在。
- `proposal/body/*.tex` 存在。
- `proposal/references.bib` 和 `proposal/bib_index.json` 存在。
- 无残留 `<<PLACEHOLDER>>`。
- 若 `compile: true`，PDF 不含明显 `??`。

### Phase 4：多模态与并行压力测试

- 测试 `pdf-parser: vision`。
- 测试 `deep-analyze-max: 4`，确认并发 cap 工作。
- 测试已有 paper pool 复用。
- 测试 subagent timeout / retry。
- 测试 cc-switch 不同 provider 下的 `model: inherit`。

验收：

- 并行时不会写坏共享文件。
- vision 失败时能降级，不会中断整个 run。
- paper pool 命中时不会重复深读。

## 9. 风险与缓解

| 风险 | 影响 | 缓解 |
|---|---|---|
| Claude Code background 行为随版本变化 | 并发调度不稳定 | agent frontmatter 显式 `background: true`，skill 中显式要求 background |
| cc-switch 当前模型不支持图片 | vision path 失败 | 默认 tex-only/legacy；vision 单独测试；失败写入 incomplete 标记 |
| 长 `SKILL.md` 占用上下文 | compaction 后规则漂移 | MVP 先直迁；稳定后把协议抽到 shared references |
| 主 agent 偷读 deep analysis | 上下文爆炸且破坏隔离 | `CLAUDE.md` + skill 内重复铁律 + smoke test 审计 |
| 多 subagent 同时写共享文件 | race condition | 每个 subagent 只写自己的 output path；主 agent 做 merge |
| `allowed-tools` 过宽 | 安全和误操作风险 | 只给四个长流程 skill；review 后再信任 workspace |
| Citation / BibTeX hallucination | proposal 不可信 | 继续强制 `tools/bibtex_fetch.py` 和 `bib_index.json` |

## 10. 推荐第一批文件改动

第一批 commit 建议只包含结构迁移，不跑完整长任务：

```text
CLAUDE.md
.claude/agents/paper-analyzer.md
.claude/agents/paper-editor.md
.claude/skills/shared-references/output-language.md
.claude/skills/shared-references/citation-discipline.md
.claude/skills/shared-references/writing-principles.md
.claude/skills/shared-references/survey-fanout-protocol.md
.claude/skills/shared-references/paper-card-contract.md
.claude/skills/idea-landscape/SKILL.md
```

第二批 commit 再迁：

```text
.claude/skills/idea-novelty/SKILL.md
.claude/skills/idea-feasibility/SKILL.md
```

第三批 commit 再迁：

```text
.claude/skills/research-proposal/SKILL.md
```

## 11. 完成标准

迁移完成不以“文件都复制过去”为标准，而以以下行为为准：

- 可以在 Claude Code 中显式调用 `/idea-landscape`、`/idea-novelty`、`/idea-feasibility`、`/research-proposal`。
- 四个 skill 都不再引用 Kimi-only 的调用语法。
- `paper-analyzer` 和 `paper-editor` 以 Claude Code `.claude/agents/*.md` 形式存在。
- 三个 survey stage 都能在 `deep-analyze-max: 1` 下完成 smoke test。
- 至少一次 `deep-analyze-max: 4` 测试显示并行 fan-out 可用。
- `paper_card.json` 是主 agent 和后续 report writer 的主要论文信息入口。
- proposal 生成链路通过 BibTeX 与 citation verification。
- README 更新为 Claude Code 主路径，Kimi 说明降级为 legacy / historical note。

## 12. 参考资料

- Claude Code Skills: <https://code.claude.com/docs/en/skills>
- Claude Code Subagents: <https://code.claude.com/docs/en/sub-agents>
- ARIS: <https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep>
- ARIS fan-out pattern: <https://raw.githubusercontent.com/wanshuiyin/Auto-claude-code-research-in-sleep/main/skills/shared-references/fan-out-pattern.md>
