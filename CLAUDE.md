# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A native-agent product for TikTok brand content. The agent takes a viral reference
video and produces a **Recipe**: a cloneable abstraction of that video, re-skinned
for one brand, structured enough that a shooter can act on it.

Two surfaces, deliberately separate:

- **`apps/workbench`** — the operator surface. Reviewing recipes, inspecting runs,
  editing brand guardrails, reading eval scores. Next.js App Router + Feishu OAuth.
- **`apps/bot-gateway`** — the Feishu surface, where the actual work happens. Meets
  users in the chat they already use.

Both call the same runtime. They differ only in how a request arrives and where
the result goes.

## Commands

```bash
pnpm install
pnpm dev                # turbo: all packages that define `dev`
pnpm typecheck          # turbo: tsc --noEmit across the workspace
pnpm test               # turbo: vitest (unit/integration — never calls a model)
pnpm lint
pnpm format

# One package
pnpm --filter @mas/core typecheck
pnpm --filter @mas/core test

# One test file, one test
cd packages/core && ./node_modules/.bin/vitest run src/run-agent.test.ts
cd packages/core && ./node_modules/.bin/vitest run -t "keeps a thrown error"

# Evals — these call the real model and cost money. Not part of `pnpm test`.
pnpm --filter @mas/evals eval
pnpm --filter @mas/evals eval -- --case <id>
```

Package scripts are invoked through `pnpm --filter <name> <script>`; every package
defines `typecheck`, `build`, `test`, `clean`.

## Architecture

### The dependency direction is one-way

```
apps/workbench ─┐
                ├─→ packages/core ─→ packages/shared
apps/bot-gateway┘         │
                          └─→ packages/feishu
packages/evals ──────────→ packages/core, packages/shared
```

`packages/shared` imports nothing from this repo. It is the schema layer — the
single place where a domain object is defined. If two packages need the same type,
it belongs there; a second definition is a bug that only surfaces after a schema
change.

The same rule applies to seed data: the four brand profiles live in
`packages/core/src/seed/brands.ts`, not in the eval fixtures. `evals` depends on
`core`, so a second copy in the fixtures would drift the moment a guardrail
changes — and the guardrails are exactly what the `should_fail` cases are built
on.

### `packages/core` is the whole product in one loop

`run-agent.ts` owns the agent loop: model call, step recording, budget enforcement,
cancellation, cost accounting. It is deliberately one file. Everything an agent
product must get right happens in *one* loop, and splitting that loop across
modules is how the budget check ends up not running on the path that matters.

`index.ts` composes it: `createRuntime()` wires the tools into an in-process MCP
server, sets the system prompt, and hands back a single `run()` method. Both apps
call that.

### Tools are defined against ports, not clients

`tools/brand.ts` declares interfaces (`BrandStore`, `ReferenceStore`, `RecipeStore`,
`VisionAnalyzer`) and builds the MCP tools against them. Production passes real
implementations; the eval harness passes fakes. The tool's prompt-visible contract
is identical in both, which is what makes agent behaviour testable without a live
Feishu tenant.

Adding a tool means updating **two** places: the tool array in `createBrandTools`
and the names in `brandToolNames()`. A tool missing from the allow-list is a silent
no-op — the hardest class of agent bug to notice.

### Tool failures are values, never exceptions

`tools/result.ts` defines the contract: `ok(text, data)` and `err(text, retryable)`,
converted by `toCallToolResult`. A handler that throws kills the entire run; a
handler that returns `isError: true` lets the model see the failure and try again.
`guard()` exists so an unexpected exception degrades instead of dying.

### The SDK configuration choices that matter

- `permissionMode: 'dontAsk'` — a headless bot has nobody to prompt. Tools off the
  allow-list are denied, not queued.
- `settingSources: []` — the SDK default already is `[]`, meaning no `CLAUDE.md` and
  no project settings are loaded into a run. This is intentional: the workflow
  prompt is the whole brief, and ambient repo config must not leak into a
  customer-facing bot. Do not "helpfully" add `'project'` here.
- `maxBudgetUsd` **plus** an in-loop cost check — the SDK limit fires after the
  expensive turn; the loop check stops before the next one.
- Accounting reads `modelUsage`, not `result.usage`. The latter is main-loop-only
  and per-turn; `modelUsage` is cumulative and includes subagents.

### Schemas are the boundary

Model output is untrusted input. `packages/shared` validates it with Zod at the
persistence boundary, so a malformed recipe fails loudly rather than becoming a
strange card in the review queue.

## Two different kinds of test

Both are required, and confusing them is the most common process failure here.

- **`pnpm test`** verifies *your code* — step mapping, budget arithmetic, schema
  validation, tool error paths. Fast, no model calls, runs in CI on every commit.
- **Eval runs** verify *the agent's judgement* — they call the real model, cost
  money, and run when behaviour changed: prompt edits, tool-schema changes, model
  upgrades, data-shape changes.

A ticket is not done when its unit tests pass. It is done when its eval cases pass.
See `docs/evals/` for the eval-set design and `packages/evals/` for the harness.

## 调用 vendored 流程 skill 时的完成判据

`implement`、`implement-spec`、`code-review` 是从上游 vendored 进来的（见 `.claude/skills/VENDOR.md`），
本地改动会在下次升级被 `rsync --delete` 覆盖。所以它们缺的那一节写在这里，而不是写进
它们的文件——写进去等于写一份注定被删的东西。

调用其中任何一个时，"完成"按下面判，不按感觉判。

### `/implement`

- ticket 的每条验收标准都有对应物：一个测试，或一条写明的人工检查。没有对应物的那条要单独列出来，说清为什么没有。
- `pnpm typecheck` 通过；改动的测试文件通过；最后跑一次 `pnpm test`。
- 如果改动碰了模型行为（提示词、工具 schema、数据形状、模型版本），eval 用例必须跑过并记录分数。**单测通过不算完成**——这是本仓库最常见的假完成。
- 汇报四段：改了什么 / 证据（命令 + 输出）/ 没做什么 / 剩下什么。

### `/implement-spec`

- 每张票单独关闭，各自带证据；不接受"整体跑通了"代替逐票证据。
- 全分支审查做过一次（`/code-review`），两条轴的结论都在。
- 汇报是一张表：票 → 状态 → 证据路径。

### `/code-review`

- Standards 与 Spec 两条轴分开写，不合并成一句"看起来没问题"。
- 每条发现带 `文件:行`、为什么是问题、严重度。
- 明说**没看什么**：哪些文件、哪些轴没有覆盖。
- 给合并结论：安全 / 需要再看 / 先别合。
- 不说通过了哪几项就不要说"通过"。空口 LGTM 视为未完成。

相邻能力：`node scripts/flow-check.mjs` 判的是 spec / build / release 三个**阶段**出口里
可机检的部分（eval 集是否存在、最近一次运行是否覆盖全部用例、有没有交付回执），
不判上面三个 skill 的完成度。两者的关系是"阶段"与"一次工作单元"，不要互相代替。

## TypeScript constraints

- **TypeScript is pinned to 5.9.3, not 7.x.** Repo-wide ESLint is not set up yet:
  only `apps/workbench` intends `next lint`, eslint is not installed in any package,
  and `pnpm lint` (→ `turbo run lint`) currently runs nothing. The pin keeps the door
  open for `typescript-eslint@8`, which declares `typescript: ">=4.8.4 <6.1.0"` and
  would break on 7.x. Revisit when typescript-eslint supports 7.
- `exactOptionalPropertyTypes: true` and `noUncheckedIndexedAccess: true` are on.
  Optional properties need `?: T | undefined` when a value may be passed through
  explicitly — the `metrics` field in `tools/brand.ts` shows the pattern.
- `verbatimModuleSyntax: true` — type-only imports need `import type`.
- Package exports point at `./src/index.ts`, so no build step is needed between
  workspace packages during development.

## Project process

This repo vendors its engineering process into `.claude/skills/` (see
`.claude/skills/VENDOR.md` for provenance and upgrade steps) and adds its own
agent-product flow on top.

Start with **`/native-agent-dev`** — it routes to the right stage of the flow:
clarify → spec → tickets → build → eval → release. Use the vendored skills
(`/implement`, `/tdd`, `/code-review`, `/diagnosing-bugs`) directly for ordinary
software work that has no model in it.

**Which skills exist where is not obvious, and guessing wrong is expensive.** Three
sources, different locations:

| Source | Count | Where | How to call it |
| --- | --- | --- | --- |
| Vendored into this repo | 34 | `.claude/skills/` | by name, e.g. `/implement` |
| Client-provided plugins | 38 | not in the repo | needs a prefix, e.g. `anthropic-skills:agent-browser` |
| Agent Native Builder | 13 | `.claude/skills/anb*` | by name, e.g. `/anb` |

A skill missing from `.claude/skills/` is **not** a skill that does not exist — check
the "source" column in `docs/skills/skill-catalog.md` before concluding anything. The
first pass at auditing this repo got that wrong and reported 42 skills as fake.

`/anb` is a second, separate flow for non-technical product builders: six stages
(idea → runs → judgeable → shipable → observable → reusable) plus five checks. It
shares the runtime with `/native-agent-dev` but not the audience. See
`ANB-README.md`.

Two gates are worth being strict about:

- **The eval set is the spec.** A spec without eval cases is a wish; every later
  argument about quality is then an opinion.
- **Diagnose layer before changing prompt.** Wrong-layer fixes are the main reason
  agent work feels slow. Order: eval → data → tool → prompt.

## Agent skills

### Issue tracker

Local markdown under `.scratch/<feature>/`, since this repo has no remote yet. See
`docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` at the repo root, ADRs in `docs/adr/`. See
`docs/agents/domain.md`.

## Current state

Honest status, so the next session does not over-estimate what exists:

- `packages/shared` — complete schemas, typechecked, exported.
- `packages/core` — runtime, tool contracts, SQLite + vod adapters, the four seed
  brands, and the store contract suite. 32 unit tests passing.
- `packages/feishu` — signature verification, decryption, event normalisation,
  `post` rich-text extraction, mention and thread ids. 24 tests passing.
- `packages/evals` — harness, 14 cases, 15 deterministic rules, store conformance,
  and an LLM rubric judge (`EVAL_RUBRIC=on`) that skips instead of passing on
  outage. 105 tests passing. The committed baseline at `baselines/current.json`
  is a real-model run with every rubric dimension scored: 14/14 pass, zero
  guardrail failures, ~$3.92 (2026-12-05, `group/auto-deepseek-v4-1-flash`).
  Transient runs are gitignored; baselines are committed. The gateway no longer
  serves the 2026-10 `opus/claude-opus-4-8` id; the working configuration is in
  "Running a real-model eval" in `docs/evals/recipe-quality.md`.
- `apps/workbench` — placeholder surface. Its design is specified; only session
  resolution and a placeholder page exist. The review UI is not built.
- `apps/bot-gateway` — live Feishu surface with both WebSocket and HTTP
  (`POST /events`) transports, idempotency, per-chat queue, reply fallback,
  SQLite thread sessions, and doctor/configure/simulate/replay/telemetry/eval
  CLIs. Recipe delivery is wired behind `RECIPE_AGENT_ENABLED` and covered end
  to end locally by `recipe-delivery.e2e.test.ts`; the read-only doctor is green
  (token, bot identity, 3 chats). A real Feishu Recipe run still needs a person
  to send a TikTok link in a group. See the Main agent section below.

See `README.md` for the feature-level description. The counts above are the
state at the last doc update; verify with `pnpm test` before quoting them.

## Main agent (2026-10-29)

- `packages/consult` — capability graph (20 nodes, 15 routes), portable knowledge
  bundle, BM25 retrieval, grounded answer composer, direct plays (false premises,
  conflict/authority/governance, follow-ups), optional Anthropic / OpenAI synthesis.
  58 tests.
- `apps/bot-gateway` — Feishu gateway in two modes: WebSocket long connection
  (default, no public URL) and HTTP webhook (`POST /events`). Idempotency, per-chat
  queue, mention matching by bot open_id, reply fallback, thread sessions persisted
  in SQLite, doctor/configure/authorize/eval CLIs. 86 tests.
- `packages/feishu` — added Feishu `post` rich-text extraction, mention open ids, and
  thread/root ids. 24 tests.
- Eval dataset: 150 cases (83 real group questions + 67 adversarial/conflict/multi-turn),
  150/150 automatic, 150 usable by manual review;
  deterministic rubric averages 0.99. LLM judge is wired but needs a key.
- Knowledge is materialised by `scripts/materialize-main-knowledge.py` because some
  Markdown files in this workspace are stored in a form Node reads as binary.
- Acceptance and limits: `docs/product/main-agent-capability-graph.md`.
