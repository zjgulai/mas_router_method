# mas-router-method

A native-agent product for TikTok brand content. Give it a viral reference video
and a brand. It returns a **Recipe**: a cloneable abstraction of that video,
re-skinned for the brand, structured enough for a shooter to act on.

The same runtime powers two surfaces. A Feishu bot does the work where users
already are. A workbench supervises it. Over time the repo grew a second agent,
Main, and a static documentation site for the method itself.

## What the system does

**Recipe agent.** `packages/core` runs one agent loop: model call, step recording,
budget enforcement, cancellation, and cost accounting. It calls MCP tools built
against ports, not clients, so production stores and eval fakes share one
tool contract. `packages/shared` defines every domain object once with Zod and
validates model output at the persistence boundary. SQLite and VOD adapters live
in `packages/core/src/adapters`. Four seed brands ship in
`packages/core/src/seed/brands.ts`.

**Main, the capability-graph consultant.** `apps/bot-gateway` hosts Main, which
answers data-product and Agent Native builder questions in Feishu groups.
`packages/consult` holds the graph (20 capability nodes, 15 problem routes), a
portable knowledge bundle, BM25 retrieval, and a grounded answer composer that
returns conclusion, location, evidence, next actions, and boundaries. It handles
false premises, conflict and authority questions, and follow-ups. Optional
Anthropic or OpenAI synthesis is controlled by `MAIN_AGENT_LLM`.

**Feishu gateway.** `apps/bot-gateway` accepts events over a WebSocket long
connection (the default, no public URL) or an HTTP webhook at `POST /events`.
It verifies signatures, normalises events, deduplicates by message id, queues
per chat, matches @-mentions by bot open_id, falls back from reply to send, and
persists thread sessions in SQLite. CLIs cover doctor, configure, authorize,
simulate, replay, telemetry, and real-eval. With `RECIPE_AGENT_ENABLED=true`,
messages with a TikTok URL route to the Recipe runtime, which acknowledges first
and delivers an interactive card plus full text when the run finishes.

**Workbench.** `apps/workbench` is a Next.js App Router surface with Feishu
OAuth. It resolves sessions and serves a placeholder page. Recipe review, run
inspection, brand guardrail editing, and eval score visibility are specified but
not built. See `docs/roadmap.md`.

**Evals.** `packages/evals` holds a 14-case Recipe harness with deterministic
rules and an LLM rubric judge (`EVAL_RUBRIC=on`). A judge outage is a skip, never
a pass. The committed baseline at `packages/evals/baselines/current.json` is a
real-model run with every rubric dimension scored: 14 cases, 14 pass, zero
guardrail failures, about $3.92 (2026-12-05, `group/auto-deepseek-v4-1-flash`
through the local gateway; see the run recipe in `docs/evals/recipe-quality.md`).
Main has a separate 150-case
dataset in `packages/consult/data/eval/main-agent-cases.json` with its own
deterministic rubric and an optional LLM judge. Do not mix the two denominators.
`pnpm test` never calls a model. Eval runs cost money and are a separate command.

**Method site and process.** `docs/site` is a static site of 32 HTML pages: an
architecture atlas, a failure atlas, a prompt library, a skill catalogue, a
capability graph, and the six-stage data-product method. The repo vendors its
engineering process into `.claude/skills/`. Start with `/native-agent-dev`, which
routes through clarify, spec, tickets, build, eval, and release. `/anb` is a
separate six-stage flow for non-technical product builders.

## Status

The runtime, schemas, both Feishu transports, Main, and the Recipe eval baseline
work. Two things are deliberately unfinished:

- The workbench is a placeholder. Its review UI is a later milestone.
- A real Feishu Recipe run is not yet verified end to end. The wiring is behind
  `RECIPE_AGENT_ENABLED` and locally covered end to end by
  `recipe-delivery.e2e.test.ts`; what remains is a person sending a TikTok link
  in a real group.

See `CLAUDE.md` for the architecture and constraints, `docs/roadmap.md` for the
risk-ordered milestones, and `GLOSSARY.md` for the vocabulary.

## Repository layout

```
apps/workbench      Next.js operator surface (session resolution, placeholder page)
apps/bot-gateway    Feishu gateway, Main agent, optional Recipe agent
packages/core       agent runtime, tool contracts, ports, SQLite and VOD adapters
packages/shared     Zod schemas, the only place a domain type is defined
packages/consult    capability graph, retrieval, grounded answer composer
packages/feishu     signature verification, decryption, event normalisation
packages/evals      eval harness, deterministic rules, rubric judge, baseline
scripts/            site generators, Feishu helpers, audit and padding checks
tools/              daily-report and padding-repair utilities
docs/               thesis, ADRs, eval design, product docs, roadmap, site
reports/            generated daily reports and audits
```

The dependency direction is one way. Both apps and `packages/evals` depend on
`packages/core`, which depends on `packages/shared` and `packages/feishu`.
`packages/shared` imports nothing from this repo.

## Requirements and setup

Use Node 22 or newer and pnpm 12.15.0. The repo pins TypeScript 5.9.3.

```bash
pnpm install
cp .env.example .env
pnpm typecheck
pnpm test
```

Fill `ANTHROPIC_API_KEY` to run either agent. Unit tests and typechecks do not
need it. `.env.example` documents every flag: Feishu credentials, the event
mode, the Main agent allow-lists, LLM and judge providers, session databases,
and the run cost ceiling.

## Commands

```bash
pnpm dev                 # turbo: every package that defines dev
pnpm typecheck           # tsc --noEmit across the workspace
pnpm test                # vitest, no model calls
pnpm lint                # turbo run lint (currently runs nothing)
pnpm format              # prettier --write .
pnpm check:padded        # guard against the host write-tool page-padding defect
pnpm check:flow          # machine-checkable flow gates
pnpm --filter @mas/core test
pnpm --filter @mas/evals eval            # real model, costs money
```

Main-specific commands:

```bash
pnpm main:check          # read-only doctor: token, bot, scopes, sample answer
pnpm main:dev            # long-connection gateway
pnpm main:simulate       # local event -> queue -> agent -> reply
pnpm main:knowledge      # rebuild packages/consult/data/sources.json
```

For first-time Feishu setup, run `python3 scripts/feishu-onboard.py`, open the
printed link in Feishu, and confirm. The script sets the event subscription to
long-connection mode and adds `im.message.receive_v1`.

## Development process

The eval set is the spec. A spec without eval cases is a wish, and every later
argument about quality becomes an opinion. When agent behaviour changes, fix in
this order: eval, data, tool, prompt. `pnpm test` verifies your code. An eval run
verifies the agent's judgement. A ticket is done only when both pass.

Vendored skills and their provenance are in `.claude/skills/VENDOR.md`. The
issue tracker is local Markdown under `.scratch/<feature>/`. Domain terms live in
one `GLOSSARY.md`; decisions live in `docs/adr/`.

## Further reading

- `docs/product/thesis.md` — the bet behind the product
- `docs/roadmap.md` — milestones ordered by risk
- `docs/product/main-agent-capability-graph.md` — Main's graph and acceptance
- `docs/evals/recipe-quality.md` — the Recipe rubric design
- `CLAUDE.md` — SDK configuration choices that must not be "helpfully" changed
