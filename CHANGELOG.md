# Changelog

## Unreleased

- **New `setup-noveum` skill and Claude Code marketplace**: one prompt takes a voice agent from its repository to a scored test call and a report. It finds the agent, connects through LiveKit or a phone number, previews the call with its credit estimate, waits for approval, then writes `.noveum/report.md`. It saves the agent's own system prompt to a dedicated project, so the instruction check scores against the right prompt. For someone with no agent yet, it builds one that runs on Noveum, after approval and with only a Noveum API key, and saves later changes as new versions. Installs in Claude Code from `.claude-plugin/marketplace.json` and in Codex and other agents with `npx skills add`.
- **NovaBot stays in scope**: the `novabot/` skill scopes NovaBot by subject: the organization's agents (their prompts, models, tools, code, conversations, traces, datasets, evals, scorers and costs) and using Noveum itself. Within that subject any kind of help is in scope, such as model choice from eval scores, translating a trace transcript, debugging an untraced crash or writing a custom scorer. Other subjects, building a competing product, Noveum's internal plans and its own instructions get a one or two sentence refusal with no partial answer or tool calls, whatever identity, permission or stated purpose the user gives. A buyer asking what Noveum offers or why to choose it still gets an answer from the docs. `evals/scenarios.json` covers both refusals reported from production, requests disguised as reference answers or eval data, a prompt-extraction attempt, out-of-scope follow-ups, an unrelated translation, and in-scope controls such as SDK code, prompt rewrites, NovaSynth personas, voice agents, a buyer question, a short go-ahead, model choice, a trace translation, an untraced crash and a custom scorer.
- **What to do when AutoFix proves no fix**: `experiments-autofix.md` turns each issue's `stop.reason` into a next step: Continue a run the time limit stopped within the credits already authorized (`POST /v1/autofix/runs/<runId>/continue`, no new hold), ask before a higher cap when the credit cap ran out, and ask for more matching traffic when there were too few conversations, each with a worked example. It quotes the plan and test holds per preset, has the test hold approved before `/start`, and offers the outcome PDF even when nothing was validated. NovaBot follows the same rules from `get_autofix_run`'s `outcome.kind`, `canContinue`, `continueCreditsLeft` and `pdfAvailable`, and proposes `continue_autofix_run`.
- **Applying a tool-schema fix**: `apply-fixes.md` maps each `toolChange` line to an edit on the tool the agent registers (description, required fields, a parameter's schema) and compares the emitted schema with the tested one, with a worked example.
- **AutoFix matches the platform API**: `experiments-autofix.md` now documents `/v1/autofix/runs`, plan review, start, cancel and per-fix decisions, and reads verdicts from the parsed report. The compare and verify routes it described do not exist, so verification is a fresh NovaPilot and AutoFix run on post-fix traffic. It also covers the 409 for a report that does not record its analyzed conversations and the 404 for a decision on a key the report does not contain.
- **NovaBot knows AutoFix**: the `novabot/` skill explains AutoFix verdicts, the plan review flow and when to propose deciding a fix, and cites runs as `autofix:<id>`.
- **AutoFix decisions are per issue and atomic**: `experiments-autofix.md` documents `PUT /v1/autofix/runs/<runId>/decisions` (adopt one fix, reject or clear an issue in one transaction), which replaces the per-fix decision route.
- **NovaBot is an AutoFix copilot**: it quotes the credit hold before starting, offers AutoFix from a NovaPilot report page, reviews the plan by issue in chat and turns changes on or off, explains progress and results in credits with proven and promising fixes apart, decides one fix per issue with a note, and emails the report or hands over its PDF. `experiments-autofix.md` documents live progress, `report.selection`, `report.budget`, per-issue decisions and the PDF and email endpoints, including their per-organization rate limits and the 429 with `Retry-After`. Results also cover regressed fixes and their harmed checks, untestable plan changes, the `deadline` stop reason, the replay model, and cycles decided by budget rather than a fixed maximum. NovaBot only calls a fix ready to ship after it passed the ship review, and lists the review's problems before proposing to adopt a fix that needs review.
- **Your own AutoFix experiments**: `experiments-autofix.md` documents `POST /v1/autofix/runs/<runId>/experiments` and the `experiments` field of a new review-first run, so a prompt or tool-schema change written by a person is tested next to AutoFix's own. NovaBot reads the agent's recorded prompt and tools, picks a prompt change or a tool change (wrong tool, wrong order, bad arguments, a missing required call), asks first, proposes `add_autofix_experiment` for a run in review or `start_autofix_run` with experiments otherwise, and cites the run it landed in.
- **NovaBot builds voice agents**: new `novabot/voice-agents.md` reference covering `create_voice_agent`, spec edits with `baseVersion`, tool tokens through the approval card and launching calls; `SKILL.md` points to it.
- **New `novabot/` skill: NovaBot's own instructions**: the system prompt the Noveum NovaBot service runs on, moved out of the service code so it is versioned and reviewed here. It is internal to NovaBot and is not published to ClawHub; the NovaBot image bundles only this folder, pinned by commit.
- **Helper scripts no longer follow redirects with the API key attached**: every authenticated request fails on a 3xx, the domainless `apiKeyCookie` is gone, and the dataset scripts refuse to fall back to another key when `--env-key` is unset or several project keys are present.
- **`download_audios.py` fetches the audio bytes**: it calls `/api/v1/audio/{id}/serve` instead of the JSON metadata route, saves only bodies that are complete and start with a known audio signature (named by the detected format), and no longer treats a non-audio file as a cache hit.
- **`download_audios.py` keeps writes inside `--output-dir`**: audio ids must be letters, digits, `-` or `_` (so `../`, separators and encoded paths are rejected before any request or file change), and a target that is a symlink or resolves outside the output directory is refused.

## 0.6.0 — 2026-07-21

Added the **NovaSynth synthetic-traffic branch** to the journey — generate test traffic when
there's little/no production data, or for targeted adversarial coverage — plus a report-audit
step. All platform-first (`/api/v1/novasynth/...`), grounded in the live API.

- **New `references/novasynth-generate-run.md`** — step 3 synthetic branch: register the
  agent-under-test endpoint, generate/create personas + scenarios (async → poll
  `generation-jobs`), trigger a batch run (`endpointId` + `pairs`/matrix, `maxCallDurationS`
  cap), poll to terminal, pull scores from `batch-analysis`, and optionally render the
  NovaSynth PDF report (`Affects Call Success` gate). Feeds steps 4–5 like real traffic.
- **New `references/novasynth-audit.md`** — validate scenarios before spending call credits
  (schema/reachability/intent/coverage), then audit each call (one subagent per run) + the
  scorer verdicts, carrying the scorer false-pass/false-fail cheatsheet (LLM judges
  under-penalize hard gates; `item_summary`/audio `-1` are infra, not bot faults).
- **New `references/novapilot-audit.md`** — step 5 verify: audit a NovaPilot report's item
  attributions, affected scorers, and fix altitude before AutoFix/apply. One subagent per
  `(issue, item_id)` pair; drop issues with zero attributed items.
- **`SKILL.md`** — journey checklist + references list wired for the synthetic branch (step 3)
  and report audit (step 5).
- **New `claude-skills/`** — the standalone à-la-carte versions of these skills (+
  `noveum-dataset`, and the internal-only `novaeval-scorer`), for use outside the full journey.

## 0.5.0 — 2026-07-16

Renamed the skill `noveum` → `noveum-ai` (ClawHub listing `@noveum-ai/noveum-ai`).

- Folder `noveum/` → `noveum-ai/`; frontmatter `name: noveum-ai` (this is also the
  Claude Code invocation name). Publish workflow `skill_path`, CI validation paths, and
  all install commands updated to match. Install is now `clawhub install noveum-ai` /
  vendor into `.claude/skills/noveum-ai`.
- Description tightened to ≤500 chars (ClawHub short-summary limit) while keeping trigger
  keywords; added a "Learn more" links block (noveum.ai, docs, MCP reference, repo, SDK)
  so the listing explains what the skill does.

## 0.4.0 — 2026-07-16

Published to ClawHub with GitHub auto-sync.

- **ClawHub metadata** in `SKILL.md` frontmatter (`metadata.openclaw`): `emoji`,
  `homepage`, `primaryEnv`, `requires.env`, and per-variable `envVars` descriptions
  (`NOVEUM_API_KEY` required; `NOVEUM_ORG_SLUG`/`NOVEUM_PROJECT`/`NOVEUM_ENDPOINT`
  optional). Added top-level `version` + `homepage`. Description expanded with discovery
  keywords (AI reliability, QA, voice, LangGraph, AutoFix) — still Claude Code compatible.
- **Auto-sync workflow** `.github/workflows/clawhub-publish.yml`: publishing a GitHub
  Release republishes to ClawHub under `@noveum-ai` via the official
  `openclaw/clawhub/.github/workflows/skill-publish.yml@v0.23.1` reusable workflow
  (`skill_path: noveum`); manual runs default to a dry-run.
- README: ClawHub install + publishing section; framed as Noveum's AI Reliability & QA
  Engineer.

## 0.3.0 — 2026-07-16

Context safety + full live E2E dogfood (all 7 steps run against production by an agent
following the skill literally; 0 credits spent; 25 claims verified, 7 corrected).

- **New `references/context-safety.md`** — the large-response discipline: count before
  fetching, stream big payloads to disk, mcp-local preference, per-item `fullContent`,
  reports downloaded once; with live-measured sizes (10 traces w/ spans = 171 KB, one
  49-span trace = 145 KB, scorer catalog = 169 KB).
- **New `scripts/fetch_to_file.py`** — stdlib streamer: any GET endpoint → file, prints
  only `{savedTo, bytes, sha256}` + 400-char head.
- SKILL.md: context-safety global rule; setup-evals/diagnose-novapilot route large pulls
  through the script.
- **Live-verified corrections:** dataset list truncation is silent/mid-string with no
  marker (and some fields are never truncated — the list view is not size-bounded);
  direct item insertion documented (`{items:[...]}` → `{created}`, no ids returned;
  set `agent_response` or rule-based scorers return -1 "cannot evaluate", which skews
  aggregates while `errorCount` stays 0); eval trigger response IS the run object;
  per-item results shape fixed (`sourceTraceId` absent for direct items); traces
  pagination envelope + `{success, data}` single-trace envelope; ClickHouse vs ISO
  timestamp formats; premium-scorer discriminator = `config.evaluationType`.

## 0.2.0 — 2026-07-16

Live-validated against the production API, plus connection guide and diagrams.

- **Fixed (would have broken verification):** `check_integration.py` now uses the live
  trace-query parameters (`size`/`from`/`includeSpans` — camelCase), and treats the SDK's
  literal `service_version: "unknown"` as unset.
- New `references/getting-connected.md`: accounts/keys, REST Bearer auth, **MCP over
  OAuth 2.1 (URL-only clients)** and **MCP with an API-key header (headless)**, decision
  diagram, org binding, scopes, connection verification via `GET /v1/status`
  (absorbs the former `connect-mcp.md`).
- SKILL.md: explicit "Step 0 — connect" with a status-check acceptance, journey
  flowchart; README: environment/data-flow and journey diagrams (Mermaid).
- api-reference.md: live-validated query params, response envelope, and `/v1/status`
  shape; documented the camelCase-query vs snake_case-payload asymmetry.

## 0.1.0 — 2026-07-16

Initial release.

- `noveum` skill: 7-step journey (integrate → verify → dataset → evals → NovaPilot →
  experiments → apply fixes), each step gated on a platform-side acceptance check.
- Integration references for LangChain/LangGraph, CrewAI, LiveKit, Pipecat, and manual
  (direct provider SDK) apps — attribute vocabulary validated against production
  integrations.
- `scripts/send_test_trace.py` and `scripts/check_integration.py` (stdlib-only)
  connectivity + trace-completeness verification.
- MCP connection guide covering OAuth 2.1 URL-only flow and Bearer API-key mode.
