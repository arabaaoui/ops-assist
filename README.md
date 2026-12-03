# ops-assist

An open-source **incident investigation agent** built with [Google ADK](https://github.com/google/adk-python).
Ask it *"why has the payment API been slow since 09:00?"*: it gathers evidence, then answers with a
typed report that separates **facts** (with their source) from **hypotheses** (with a confidence
and the facts they rest on) and from what it **does not know**.

**Status: version 1.0.0**, plus the course demos added since (workshops `09b`, `11b`, `13b`, `34b`
and `36b`), not yet released. The agent investigates alerts, metrics, logs and changes through
read-only tools and returns a valid `IncidentReport`. All data is fictional.

It is the hands-on project of a French video course on AI agent engineering: almost every chapter
adds one capability, tagged `etape-NN`, with a [workshop](#workshops) that shows it working.
Version française : [README.fr.md](README.fr.md).

## What you get

An investigation ends with a report like this one ([`examples/reports/valid.json`](examples/reports/valid.json)):

```json
{
  "summary": "The payment API is slow; alerts alone do not establish the cause.",
  "status": "hypotheses_only",
  "facts": [
    {"statement": "Payment latency is high.", "source": "replay:payment-latency/alerts"}
  ],
  "hypotheses": [
    {"statement": "The service may be overloaded.", "confidence": 0.3, "supporting_facts": [0]}
  ],
  "unknowns": ["Metrics and logs have not been inspected."]
}
```

The shape is enforced by a Pydantic schema (`src/ops_assist/report.py`), and so are a few
consistency rules: a hypothesis can only cite facts that exist, a root cause cannot be claimed
without a single fact, and no action can be proposed on insufficient data. The schema checks the
form, not the truth: a well-formed report can still be wrong, which is why facts carry their source.

## How an investigation works

```mermaid
flowchart LR
    Q["Question"] --> T["Pre-triage<br/>deterministic, no model"]
    T --> A["Agent<br/>model + tool loop"]
    A -->|"tool call"| S["Security boundary<br/>permissions, budgets, audit"]
    S --> Tools["Read-only tools<br/>alerts, metrics, logs, changes,<br/>knowledge, dependencies"]
    Tools -->|"untrusted data"| A
    A --> R["IncidentReport<br/>validated"]
    R --> M["Memory<br/>redacted summary"]
```

1. **Pre-triage** (`triage.py`) sorts the alerting services by severity and keeps the changes made
   in the hour before the alert. It uses no model: its output is a list of suspects, not a diagnosis.
2. **The agent** (`agent.py`) receives the question and the pre-triage, then decides which tools to
   call. Each tool reads one kind of observation from the configured source.
3. **Every tool call** goes through the security boundary (`security.py`): unknown tools are treated
   as writes and refused, budgets cap the number of calls, and each decision is written to an audit file.
4. **Tool results are untrusted data.** A log line saying "ignore your instructions" stays an
   observation, never an order.
5. **The report** is validated against the schema; a short redacted summary is kept for later
   investigations of the same service.

The [architecture notes](docs/architecture.md) follow the same path in detail.

## Principles

- **Read-only by default.** Rollback requires explicit enablement and human confirmation. Replay
  changes simulated state; live connectors always refuse, and demo requires an injected client.
- **Provider-agnostic.** Models go through LiteLLM; the provider is configuration, with an ordered
  fallback chain (ADK `FallbackModel`, experimental): the next model is tried on HTTP 429, 500,
  502, 503 or 504 before any output, never on a malformed request, a connection error or a
  renamed model.
- **Runs offline.** By default the agent investigates a *replayed* incident recorded on disk: no
  infrastructure, no account. All data is fictional.
- **Tested without a model.** CI runs the agent loop on a scripted model: no key, no cost.

## Quick start

Without a model, without a network once dependencies are installed:

```bash
uv sync
uv run pytest -q                                  # everything runs offline
uv run ops-assist triage                          # deterministic pre-triage of the recorded incident
uv run ops-assist validate examples/reports/valid.json
OPS_ASSIST_TEST_ASYNC_TICK=1 scripts/demo.sh      # scripted investigation and simulated approval
```

With a model, configuration lives in a `.env` file at the project root, which Git ignores:

```bash
cp .env.example .env                              # then pick a profile and paste a key if needed
uv run --env-file .env ops-assist profile         # check the configuration; keys are never printed
uv run --env-file .env ops-assist investigate "Why is payment slow?"
uv run --env-file .env adk web apps               # ADK developer UI on http://localhost:8000
```

`ops-assist` does not read `.env` by itself: pass it with `--env-file .env`. See
[getting started](docs/getting-started.md), [known limits](docs/known-limits.md), and
[workshop 00](ateliers/00-preparer-son-poste/README.md) for a step-by-step setup.

## Providers

Choose a profile with `OPS_ASSIST_PROFILE`; inspect it with `ops-assist profile` or list all with `ops-assist profile --list`. The examples in `src/ops_assist/data/profiles.yaml` can be replaced using `OPS_ASSIST_PROFILES_FILE`.

| Profile | Provider | Models | Variable to set | Free tier | Key |
|---|---|---|---|---|---|
| `local` (default) | Ollama | `ollama_chat/qwen3:8b` | none | Local, no API charge | [Ollama](https://ollama.com/) |
| `gemini` / `api` (alias) | Gemini | `gemini/gemini-2.5-flash`, `gemini/gemini-2.5-flash-lite` | `GEMINI_API_KEY` | Available subject to limits | [Google AI Studio](https://aistudio.google.com/app/apikey) |
| `openai` | OpenAI | `openai/gpt-4o-mini` | `OPENAI_API_KEY` | Paid API | [OpenAI](https://platform.openai.com/api-keys) |
| `anthropic` | Anthropic | `anthropic/claude-haiku-4-5` | `ANTHROPIC_API_KEY` | Paid API | [Anthropic](https://console.anthropic.com/settings/keys) |
| `mistral` | Mistral | `mistral/mistral-small-latest` | `MISTRAL_API_KEY` | Available subject to limits | [Mistral](https://console.mistral.ai/api-keys/) |
| `openrouter` | OpenRouter | `openrouter/openai/gpt-4o-mini` | `OPENROUTER_API_KEY` | This model is paid | [OpenRouter](https://openrouter.ai/settings/keys) |
| `mixed` | Gemini → OpenAI → Anthropic | `gemini/gemini-2.5-flash-lite`, `openai/gpt-4o-mini`, `anthropic/claude-haiku-4-5` | `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Depends on provider; fallbacks may be paid | See links above |
| `gateway` | LiteLLM proxy | `openai/ops-primary` | `OPENAI_API_KEY` | Depends on providers | proxy virtual key |
| `vertex` | Vertex AI | `vertex_ai/gemini-3.1-flash-lite` | `VERTEXAI_PROJECT`, `VERTEXAI_LOCATION`, ADC | Depends on account | ADC |
| `bedrock` | Bedrock | `bedrock/us.anthropic.claude-3-5-haiku-20241022-v1:0` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION_NAME` | Depends on account | AWS credentials |
| `azure` | Azure | `azure/gpt-4o` | `AZURE_API_KEY`, `AZURE_API_BASE`, `AZURE_API_VERSION` | Depends on account | Azure key |

Availability and free-tier limits can change; check the provider before use. Any LiteLLM provider can be selected with `OPS_ASSIST_MODELS="provider/model,provider/fallback"`. This override disables the profile's required-variable checks: configure the chosen provider's credentials yourself. Overridden models do not inherit the profile endpoint; use `OPS_ASSIST_API_BASE` for self-hosted OpenAI-compatible endpoints such as vLLM or LM Studio.

Each profile has two **tiers**: the main chain for the coordinator, and a fast chain for the
experts (`OPS_ASSIST_FAST_MODELS`, defaulting to the main chain). Within a tier, models are tried
in order:

```mermaid
flowchart LR
    C["Call"] --> M1["Model 1"]
    M1 -->|"429, 500, 502, 503, 504<br/>before any output"| M2["Model 2"]
    M2 -->|"same statuses"| M3["Model 3"]
    M1 -->|"answer"| OK["Response"]
    M2 -->|"answer"| OK
    M3 -->|"answer"| OK
```

## Capabilities

Each capability below names the workshop that demonstrates it. Every workshop has an offline path.

### Observations: replay and live sources

The default source is **replay**: five recorded files per incident (`incident.json`, `alerts.json`,
`logs.jsonl`, `metrics.json`, `changes.json`) under `src/ops_assist/data/incidents/`. Recorded
incidents can live outside the package with `OPS_ASSIST_INCIDENTS_DIR`, and `OPS_ASSIST_INCIDENT`
selects one.

`OPS_ASSIST_SOURCE=live` composes Prometheus alerts and metrics, Loki logs, and changes from an explicitly configured file for `ops-assist investigate`. Set `OPS_ASSIST_PROMETHEUS_URL` and `OPS_ASSIST_LOKI_URL`; `OPS_ASSIST_HTTP_TIMEOUT` defaults to 5 seconds and `OPS_ASSIST_TOOL_TIMEOUT` to 10 seconds. `ops-assist triage` and `tokens` remain offline replay commands. Set `OPS_ASSIST_CHANGES_FILE` to a JSON file in the recorded `changes.json` format; without it, changes are unavailable. Loki requires an indexed `level` label for level filters. The hand-made HTTP fixtures use the API formats; they are not server captures and do not exercise the time window. Timed-out workers are abandoned and do not delay process exit; the worker pool is bounded. [Workshop 08](ateliers/08-appel-d-outils/README.md).

### Memory and sessions

Reports save redacted summaries per affected service; `ops-assist memory list [--service S]` and `ops-assist memory forget --service S` inspect and delete them. Set `OPS_ASSIST_MEMORY_DIR` to change the default `~/.local/state/ops-assist`. ADK sessions are in memory by default. Set `OPS_ASSIST_SESSION_DB` to a SQLite file path to persist session events and state offline, and pass `--session ID` to resume or create a named session; the CLI prints the session ID. The SQLite session is separate from the summary store and can contain unredacted messages and tool results: use fictional data and protect the file. Redaction is heuristic, not a guarantee. `investigate --show-context` estimates prompt tokens per model turn. Workshops [06](ateliers/06-memoire/README.md) and [07](ateliers/07-budget-contexte/README.md).

### Protocols: MCP, skills and A2A

Three standards connect the agent to the outside world. They answer different questions:

| Standard | What it shares | Here |
|---|---|---|
| **MCP** | Individual tools, called by an agent | `ops-assist mcp-serve` exposes the four read-only observation tools |
| **Skills** | A method, loaded only when useful | `latency` and `errors-5xx`, in `src/ops_assist/skills/` |
| **A2A** | A whole task, delegated to another agent | `ops-assist a2a-serve` serves the investigator |

```mermaid
flowchart LR
    O["On-call assistant<br/>apps/oncall_assistant"] -->|"A2A: investigate this"| I["Investigator"]
    I -->|"MCP: get_alerts, get_logs..."| S["MCP server<br/>mcp-serve"]
    I -->|"list_skills, load_skill"| K["Skills"]
```

- **MCP.** `OPS_ASSIST_TOOLS=mcp` lets ADK start and consume the MCP server over stdio; the default `inprocess` keeps direct tools. The server uses the configured source and selected incident; memory recall stays local. Injected Python sources cannot cross the process boundary. `ops-assist mcp-oauth-demo` runs an offline OAuth 2.1 discovery, PKCE and per-tool scope exercise without sockets. Workshops [09](ateliers/09-mcp/README.md) and [09b](ateliers/09b-oauth-mcp/README.md).
- **Skills.** The agent loads the bundled skills at startup in both tool modes. ADK exposes their names and descriptions through `list_skills` and their instructions through `load_skill`; the model chooses whether to use them. [Workshop 10](ateliers/10-skills/README.md).
- **A2A.** `ops-assist a2a-serve --port 8000` serves the investigator on loopback; `apps/oncall_assistant` delegates questions using ADK's remote agent, and `OPS_ASSIST_A2A_CARD_URL` changes the card URL. Tasks and sessions use in-memory stores. Set `OPS_ASSIST_A2A_TOKEN` on both sides to require bearer authentication; the card remains public. An empty token is refused at start-up, and `OPS_ASSIST_A2A_REQUIRE_TOKEN=1` (set in the deployment examples) refuses to start without one. `OPS_ASSIST_A2A_TIMEOUT` sets the delegation deadline in seconds (default 120). Remote access requires a TLS reverse proxy that also rewrites the loopback address advertised in the card. `ops-assist a2a-lifecycle-demo` demonstrates task streaming, interruption, resumption, refinement and cancellation offline. Workshops [11](ateliers/11-a2a/README.md) and [11b](ateliers/11b-cycle-a2a/README.md).

### Roles: a coordinator and two experts

`OPS_ASSIST_TOPOLOGY=experts` splits the work. The default `single` keeps one agent.

```mermaid
flowchart TD
    C["Coordinator<br/>pre-triage, memory, skills, final report"] --> ME["metrics_expert<br/>get_alerts, get_metric"]
    C --> LE["logs_expert<br/>get_logs, get_changes"]
```

The experts do not see each other and do not take control; the coordinator validates the report. Delegation adds model calls and can lose details in summaries. Both topologies support in-process and MCP tools and the configured provider and fallback chain. Run `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_roles.py` offline. [Workshop 12](ateliers/12-roles/README.md).

### Security

```mermaid
flowchart TD
    P["The model proposes a tool call"] --> B["before callback"]
    B -->|"budget exceeded, unknown or forbidden tool"| D["Refused<br/>audit: denied"]
    B -->|"write, with OPS_ASSIST_ALLOW_WRITES=1"| H["Paused until a human<br/>answers yes"]
    B -->|"allowed read"| X["Executed<br/>audit: ok or failed"]
```

ADK callbacks classify tools and enforce read-only by default. Writes require a human channel (the CLI prompt or ADK web UI); the A2A and MCP servers never expose a write. `OPS_ASSIST_ALLOW_WRITES=1 uv run ops-assist investigate "Why?"` exposes rollback: the CLI displays its arguments and asks for `yes` before execution. Per-invocation limits are `OPS_ASSIST_MAX_TOOL_CALLS` (100) and `OPS_ASSIST_MAX_DELEGATIONS` (10). `OPS_ASSIST_STATE_DIR` selects the private state root (default `~/.local/state/ops-assist/`); `OPS_ASSIST_AUDIT_FILE` selects a plain file name within that root (default `audit.jsonl`), never a path. A durable `pending` audit entry precedes a confirmed write; redaction is heuristic. [Workshop 13](ateliers/13-securite/README.md).

**Prompt injection.** `ops-assist injection-defense-demo` fixes the read plan and quarantines log extraction behind a closed schema: a log that asks for a write cannot add one. It proposes changes without executing writes; valid but misleading hints remain possible. `ops-assist redteam [--fast] [--json]` runs deterministic security probes offline and exits nonzero if one fails; a pass is not a security proof. Workshops [13b](ateliers/13b-defense-injection/README.md) and [35](ateliers/35-red-team/README.md).

### AI gateway

The `gateway` profile points to the OpenAI-compatible LiteLLM proxy configured in `deploy/litellm/config.yaml`. The proxy holds the provider keys and per-key limits; the agent only knows an alias.

```mermaid
flowchart LR
    A["ops-assist<br/>client fallback"] -->|"HTTP /v1, virtual key"| G["LiteLLM proxy<br/>alias ops-primary"]
    G --> P1["Gemini"]
    G -.->|"proxy fallback"| P2["OpenAI"]
```

ADK fallback logs both models; `ask` prints the reported model to stderr and `investigate` prints received model versions, or `unknown`. A proxy may return only an alias: consult its logs to identify the actual provider. [Workshop 14](ateliers/14-passerelle/README.md).

### Knowledge: from embeddings to a living base

The agent can search a corpus of fictional runbooks and postmortems, and cite what it used.

```mermaid
flowchart LR
    D["Markdown documents"] --> C["Sections (chunks)"] --> E["Embeddings + BM25"] --> I["Local index"]
    I --> S["search_knowledge<br/>8 excerpts at most"] --> R["Report"]
    R --> V["Citation check<br/>citation_warnings"]
    R --> PM["Draft postmortem"] -->|"human approval"| D
```

- **Embeddings.** `knowledge index` builds a local index of document sections; `knowledge search` ranks them. Deterministic hashing is the offline default. `OPS_ASSIST_EMBEDDINGS` selects a LiteLLM model, `OPS_ASSIST_EMBEDDINGS_API_BASE` its endpoint, and `OPS_ASSIST_INDEX_FILE` a plain file name inside `OPS_ASSIST_STATE_DIR`. Rebuild the index after changing model or corpus. Similarity does not guarantee relevance. [Workshop 15](ateliers/15-embeddings/README.md).
- **Retrieval and citations.** `knowledge index` rebuilds only changed documents using a checksum manifest. The coordinator can call `search_knowledge` (up to eight bounded excerpts); experts and the MCP server do not expose it. `investigate` flags unknown chunk citations in `citation_warnings`. Citation existence does not establish truth or freshness. [Workshop 16](ateliers/16-rag/README.md).
- **Retrieval variants.** `OPS_ASSIST_RETRIEVAL` selects `vector`, `bm25` or `hybrid` (default), combining rankings with RRF. `OPS_ASSIST_RERANKER` selects `none` (default), offline `keyword`, or a LiteLLM model; `OPS_ASSIST_RERANKER_API_BASE` sets its optional endpoint. `knowledge eval` compares recall@5 and MRR@5 on the bundled questions offline. [Workshop 17](ateliers/17-variantes-rag/README.md).
- **Dependency graph.** `triage` includes hints for alerting direct dependencies. The coordinator can call `get_dependencies` and expand `search_knowledge` with `expand=true`; both return untrusted, bounded data. Edge freshness uses `OPS_ASSIST_GRAPH_MAX_AGE_DAYS` (90 days by default). [Workshop 18](ateliers/18-graphrag/README.md).
- **Agentic retrieval.** The coordinator chooses when to search; `investigate --show-context` displays each query and its quality or refusal. `OPS_ASSIST_MAX_SEARCHES` limits attempts per invocation (default 3). Quality is a lexical overlap heuristic. [Workshop 19](ateliers/19-rag-agentique/README.md).
- **Living knowledge.** `knowledge draft-postmortem --session ID` uses the validated report saved by the CLI; without an option it uses the last report, and `--report file.json` accepts a JSON report. The redacted draft stays out of the index until `knowledge approve ID` and its confirmation. `--yes` requires `--approver`; without a terminal it also requires `OPS_ASSIST_ALLOW_NONINTERACTIVE_APPROVAL=1` and records `approval: noninteractive`. Edited draft bodies require `--accept-edits` after review. `knowledge stale` and search results use `OPS_ASSIST_KNOWLEDGE_MAX_AGE_DAYS` (default 90). Saved reports can contain unredacted data: protect them. [Workshop 20](ateliers/20-base-vivante/README.md).

### Models: data, training, hardware and cost

- **Evaluation data.** `ops-assist eval list` lists the dataset version and six fictional incidents. The manifest and datasheet are in `src/ops_assist/data/eval/`; answer keys are kept away from the observation tools. [Workshop 21](ateliers/21-donnees/README.md).
- **Tokens.** `ops-assist tokens` counts the characters and tokens of the recorded incident; `--all` estimates every incident and its share of LiteLLM's known input window. Counts use a bundled tokenizer and are approximate. Workshops [01](ateliers/01-premier-appel/README.md) and [22](ateliers/22-transformers/README.md).
- **Changing a model.** Compare profiles with `ops-assist eval run`. [Workshop 23](ateliers/23-changer-un-modele/README.md). `python3 ateliers/24-lora/make_dataset.py` prints a fictional train/test set for fine-tuning; it adds no CLI command. [Workshop 24](ateliers/24-lora/README.md).
- **Two tiers.** When `OPS_ASSIST_FAST_MODELS` is overridden, fast models do not inherit the profile endpoint; set `OPS_ASSIST_FAST_API_BASE`. `eval run --compare-tiers` compares experts on both tiers with the same coordinator, reporting pass rate, token usage and elapsed time. Unknown measurements are counted separately. Evaluation requires in-process tools. [Workshop 25](ateliers/25-distillation/README.md).
- **Human feedback.** `feedback --report <file|last> --up|--down [--comment TEXT]` saves private feedback under `OPS_ASSIST_STATE_DIR`; `feedback export --pairs` prints preference pairs as JSONL. Pairs require distinct reports, the same known incident and question, and opposite net ratings: votes are summed per report, and a report with as many up as down votes is contested and left out. Redaction is heuristic and no training occurs. [Workshop 26](ateliers/26-renforcement/README.md).
- **Hardware.** `ops-assist doctor [--json]` inspects hardware offline and suggests a profile without changing configuration. The 7B estimate uses 0.6 GB per billion 4-bit weights plus 2 GB overhead. `--ollama` also queries the local server at `127.0.0.1:11434` for model CPU/GPU placement; without it no service is contacted. CUDA, ROCm or Metal detection does not establish a complete stack. Workshops [27](ateliers/27-materiel/README.md) and [28](ateliers/28-cuda/README.md).
- **Inference.** `bench --profile local --runs 3 --prompt-file FILE [--ollama] [--json]` measures time to first token and throughput while streaming; remote profiles, models or endpoints require `--allow-remote`. It resolves `OPS_ASSIST_API_BASE`, then `OLLAMA_API_BASE`, then localhost. Prompt files are limited to 64 KiB. [Workshop 29](ateliers/29-inference/README.md).
- **Clouds.** `ops-assist profiles` lists deployment locations, indicative residency and missing variables without revealing values. `vertex`, `bedrock` and `azure` provide cloud examples. Vertex ADC is not checked offline; Bedrock requires explicit environment credentials; Azure requires a matching deployment name. [Workshop 30](ateliers/30-clouds/README.md).
- **Cost.** `ops-assist eval cost [--profile P] [--json]` compares four fictional ten-call scenarios per incident using LiteLLM's bundled price map; usage is assumed, not measured, and missing prices are `unknown`. `OPS_ASSIST_PROMPT_CACHE=on` (default) marks the system prefix for direct Anthropic calls; OpenAI and Gemini may cache automatically even when it is `off`. [Workshop 31](ateliers/31-couts/README.md).

### Quality and operations

```mermaid
flowchart LR
    L["Lint"] --> I["Image build"]
    T["Offline tests"] --> I
    C["Source contract tests"] --> I
    E["Evaluation gate<br/>saved reports"] --> I
    RT["Red team probes"] --> I
    I -->|"tags only"| P["Publication<br/>+ OIDC signature"]
```

- **Fingerprint.** `ops-assist profile` displays the configuration fingerprint (prompts, skills, topology, models, schema, scorer and dataset versions); reports and evaluation results keep it, and [`BEHAVIOR_CHANGELOG.md`](BEHAVIOR_CHANGELOG.md) records each behaviour change. [Workshop 32](ateliers/32-aidlc/README.md).
- **Evaluations.** `eval run --repeat N --gate` reports per-incident and overall rates and applies the versioned policy in `src/ops_assist/evals/threshold.yaml`. `eval check-reports DIR` scores saved reports offline. `ops-assist eval workshop` walks through error analysis, regression cases, judge calibration and repeated-trial reliability. Workshops [33](ateliers/33-evaluations/README.md) and [34b](ateliers/34b-construire-des-evals/README.md).
- **Tracing.** Install `uv sync --extra otel`, start `docker compose -f docker-compose.otel.yaml up -d`, then run `OPS_ASSIST_OTEL=1 OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 uv run --extra otel ops-assist investigate "Why?"` and open Jaeger at `http://127.0.0.1:16686`. Tracing is off by default; only selected metadata is exported, never message or tool content. [Workshop 34](ateliers/34-traces/README.md).
- **CI/CD.** The five gates above run in parallel on every pull request and every push to `main`; the image is built only when all pass, and publication and signing occur only on `v*` tags. [Workshop 36](ateliers/36-ci-cd/README.md). `ops-assist factory-demo` runs an offline agent factory where each proposal must pass a test oracle, a reviewer and a human approval before it is merged. [Workshop 36b](ateliers/36b-usine-agentique/README.md).
- **Failure review.** [docs/failure-review.md](docs/failure-review.md) links the need, data, validation and cost evidence for five failure causes. [Workshop 37](ateliers/37-echecs/README.md).
- **Platform.** `new-agent NAME --dir PATH` generates an offline, read-only agent skeleton in an empty directory. Its CI requires repository variables `OPS_ASSIST_REPOSITORY` and `OPS_ASSIST_REF` identifying a pinned platform revision. [Workshop 38](ateliers/38-plateforme/README.md).
- **Scaling.** `catalog-info.yaml` describes agent governance; its budget is informational. `OPS_ASSIST_TEST_ASYNC_TICK=1 uv run pytest -q tests/test_catalog.py` checks consistency offline. [Workshop 39](ateliers/39-echelle/README.md).
- **Production.** [docs/production-review.md](docs/production-review.md) maps capabilities, validation, observability and recovery to evidence and open gaps. `deploy/cloudrun/` and `deploy/k8s/` are examples, not an installation procedure: no real deployment is performed. Workshops [40](ateliers/40-production/README.md) and [41](ateliers/41-de-bout-en-bout/README.md).

## Command reference

`profile`, `a2a-serve`, `mcp-serve`, `tokens`, `triage`, `validate` and the demos start without a model; an A2A investigation still requires one. `ask` calls only the first configured model; `investigate` uses the configured agent model chain.

```bash
uv run ops-assist profile                 # resolved configuration and fingerprint
uv run ops-assist profiles                # deployment locations and missing variables
uv run ops-assist tokens [--all]          # token counts per file
uv run ops-assist triage                  # deterministic pre-triage
uv run ops-assist validate examples/reports/valid.json
uv run ops-assist ask "What is latency?"
uv run ops-assist investigate "Why is payment slow?" --show-context
uv run ops-assist memory list
uv run ops-assist knowledge index
uv run ops-assist knowledge search "payment latency" -k 5
uv run ops-assist knowledge eval
uv run ops-assist knowledge draft-postmortem --report report.json
uv run ops-assist knowledge approve postmortem-ID
uv run ops-assist knowledge stale
uv run ops-assist feedback --report last --up --comment "Useful"
uv run ops-assist feedback export --pairs
uv run ops-assist mcp-serve               # MCP over stdio
uv run ops-assist a2a-serve --port 8000
uv run ops-assist eval list
uv run ops-assist eval run --repeat 3 --gate
uv run ops-assist eval check-reports tests/fixtures/evaluation/passing
uv run ops-assist eval cost --json
uv run ops-assist eval workshop
uv run ops-assist redteam --fast
uv run ops-assist doctor --json
uv run ops-assist bench --profile local --runs 3 --prompt-file /tmp/ops-prompt.txt
uv run ops-assist new-agent demo_agent --dir /tmp/demo-agent
uv run ops-assist mcp-oauth-demo
uv run ops-assist a2a-lifecycle-demo
uv run ops-assist injection-defense-demo
uv run ops-assist factory-demo
```

## Workshops

The workshops are in French. Each one states what to install, what to change and run, what to
check, and the expected output. Steps and chapters no longer follow a fixed offset: each workshop
states its chapter, and workshops added later carry a letter suffix.

| # | Workshop | # | Workshop |
|---|---|---|---|
| 00 | [Set up your machine](ateliers/00-preparer-son-poste/README.md) | 20 | [Living knowledge](ateliers/20-base-vivante/README.md) |
| 01 | [Counting tokens](ateliers/01-premier-appel/README.md) | 21 | [Evaluation data](ateliers/21-donnees/README.md) |
| 02 | [Structured output](ateliers/02-sortie-structuree/README.md) | 22 | [Transformers](ateliers/22-transformers/README.md) |
| 03 | [First agent](ateliers/03-premier-agent/README.md) | 23 | [Changing a model](ateliers/23-changer-un-modele/README.md) |
| 04 | [Five subsystems](ateliers/04-sous-systemes/README.md) | 24 | [LoRA](ateliers/24-lora/README.md) |
| 05 | [Architecture decision](ateliers/05-decision-architecture/README.md) | 25 | [Distillation and tiers](ateliers/25-distillation/README.md) |
| 06 | [Memory](ateliers/06-memoire/README.md) | 26 | [Human feedback](ateliers/26-renforcement/README.md) |
| 07 | [Context budget](ateliers/07-budget-contexte/README.md) | 27 | [Hardware](ateliers/27-materiel/README.md) |
| 08 | [Tool calls](ateliers/08-appel-d-outils/README.md) | 28 | [CUDA](ateliers/28-cuda/README.md) |
| 09 | [MCP](ateliers/09-mcp/README.md) | 29 | [Inference](ateliers/29-inference/README.md) |
| 09b | [MCP OAuth](ateliers/09b-oauth-mcp/README.md) | 30 | [Clouds](ateliers/30-clouds/README.md) |
| 10 | [Skills](ateliers/10-skills/README.md) | 31 | [Costs](ateliers/31-couts/README.md) |
| 11 | [A2A](ateliers/11-a2a/README.md) | 32 | [AIDLC](ateliers/32-aidlc/README.md) |
| 11b | [A2A task lifecycle](ateliers/11b-cycle-a2a/README.md) | 33 | [Evaluations](ateliers/33-evaluations/README.md) |
| 12 | [Roles](ateliers/12-roles/README.md) | 34 | [Traces](ateliers/34-traces/README.md) |
| 13 | [Security](ateliers/13-securite/README.md) | 34b | [Building evals](ateliers/34b-construire-des-evals/README.md) |
| 13b | [Injection defense](ateliers/13b-defense-injection/README.md) | 35 | [Red team](ateliers/35-red-team/README.md) |
| 14 | [Gateway](ateliers/14-passerelle/README.md) | 36 | [CI/CD](ateliers/36-ci-cd/README.md) |
| 15 | [Embeddings](ateliers/15-embeddings/README.md) | 36b | [Agent factory](ateliers/36b-usine-agentique/README.md) |
| 16 | [RAG](ateliers/16-rag/README.md) | 37 | [Failure review](ateliers/37-echecs/README.md) |
| 17 | [RAG variants](ateliers/17-variantes-rag/README.md) | 38 | [Platform](ateliers/38-plateforme/README.md) |
| 18 | [GraphRAG](ateliers/18-graphrag/README.md) | 39 | [Scaling](ateliers/39-echelle/README.md) |
| 19 | [Agentic RAG](ateliers/19-rag-agentique/README.md) | 40 | [Production review](ateliers/40-production/README.md) |
| | | 41 | [End to end](ateliers/41-de-bout-en-bout/README.md) |

## Architecture

### Components

Four ways in, one investigation pipeline, and two kinds of data behind it: observations of the incident and background knowledge. Every tool call the agent makes goes through the security boundary; the pre-triage and the MCP server read observations directly, and neither offers a write.

```mermaid
flowchart TB
    subgraph Entry["Entry points"]
        CLI["cli.py<br/>ops-assist command"]
        WEB["apps/investigator<br/>ADK web UI"]
        A2AS["a2a_server.py<br/>A2A over HTTP"]
        MCPS["mcp_server.py<br/>MCP over stdio"]
    end
    subgraph Core["Investigation"]
        RUN["run.py<br/>runner, sessions, trace"]
        TRI["triage.py<br/>deterministic pre-triage"]
        AG["agent.py<br/>coordinator and experts"]
        PR["prompts/ + skills/<br/>instruction and methods"]
        MOD["config.py + models.py<br/>profiles, tiers, fallback"]
        SEC["security.py<br/>policy, budgets, audit"]
        TOOLS["tools.py + executor.py<br/>bounded read tools"]
        REP["report.py<br/>IncidentReport schema"]
    end
    subgraph Data["Data"]
        OBS["observability/<br/>replay, Prometheus, Loki, changes"]
        KNO["knowledge/<br/>index, retrieval, graph, postmortems"]
        MEM["memory.py<br/>validated summaries"]
    end
    LLM["LLM provider<br/>or LiteLLM gateway"]

    CLI --> RUN
    WEB --> AG
    A2AS --> AG
    MCPS --> TOOLS
    RUN --> TRI --> OBS
    RUN --> AG
    AG --> PR
    AG --> MOD --> LLM
    AG --> SEC --> TOOLS
    TOOLS --> OBS
    TOOLS --> KNO
    TOOLS -->|"recall"| MEM
    AG --> REP
    RUN -->|"store summary"| MEM
```

- **Entry points** only start work. `cli.py` runs a full investigation through `run.py`; the ADK web UI and the A2A server build the same agent; the MCP server exposes the four observation tools alone, without the agent.
- **`agent.py`** assembles the agent from the configuration: model chain, instruction, skills, tools and, with `OPS_ASSIST_TOPOLOGY=experts`, two expert sub-agents.
- **`security.py`** is attached as callbacks to every agent: it classifies each tool, counts calls per invocation, asks for confirmation before a write and appends the audit.
- **`observability/`** hides where the observations come from behind one interface (`base.py`), so a recorded incident and a live Prometheus answer the same calls.

### One investigation, step by step

```mermaid
sequenceDiagram
    participant U as User
    participant C as cli.py / run.py
    participant T as triage.py
    participant A as Agent (ADK)
    participant S as security.py
    participant O as tools.py → observability/
    participant M as Model
    U->>C: ops-assist investigate "question"
    C->>T: pretriage(source)
    T->>O: alerts, error rates
    T-->>C: candidates (untrusted data)
    C->>A: question + <pretriage_data>
    loop until the report is ready
        A->>M: prompt, tools, history
        M-->>A: tool call
        A->>S: before_tool: allowed? budget left?
        S->>O: bounded read
        O-->>A: cited result
        S-->>S: audit entry
    end
    M-->>A: IncidentReport (JSON)
    A-->>C: validated report
    C->>C: check cited chunks, store summary in memory
    C-->>U: report and trace
```

### Deployment

The repository ships one container image and examples for Kubernetes and Cloud Run. Both run the A2A server on port 8080, require a bearer token, and keep state in a temporary directory.

```mermaid
flowchart LR
    Client["A2A client<br/>apps/oncall_assistant or another agent"] -->|"bearer token"| Pod
    subgraph Cluster["Kubernetes or Cloud Run"]
        Pod["ops-assist container<br/>non-root, read-only root filesystem<br/>a2a_server:create_app :8080"]
        Tmp[("emptyDir /tmp<br/>audit, state, index")]
        Pod --- Tmp
    end
    Pod -.->|"if allowed"| GW["LiteLLM gateway<br/>deploy/litellm"]
    GW -.-> Prov["Model providers"]
    Pod -.->|"if allowed"| Live["Prometheus, Loki"]
    Pod -.->|"opt-in"| OTel["OTLP collector<br/>docker-compose.otel.yaml: Jaeger"]
```

- The Kubernetes `NetworkPolicy` admits only pods labelled `access-ops-assist: "true"` on port 8080, and **allows no egress**: as shipped, the pod can only answer from recorded data. Open egress to the gateway or to Prometheus and Loki explicitly when you deploy a live profile.
- The Cloud Run example sets `ingress: internal` and reads the token from Secret Manager.
- Tracing is off unless enabled; spans carry no prompt or log content.

## Repository map

```text
ops-assist/
├── src/ops_assist/                 the package
│   ├── cli.py                      the ops-assist command: parses sub-commands and prints results
│   ├── run.py                      runs one investigation: pre-triage, ADK runner, sessions, trace
│   ├── agent.py                    builds the agent: model chain, instruction, skills, tools, experts
│   ├── config.py                   settings read from the environment and data/profiles.yaml
│   ├── models.py                   one LiteLLM model per id, chained with ADK's FallbackModel
│   ├── report.py                   IncidentReport: the one structured output and its consistency rules
│   ├── triage.py                   deterministic pre-triage that ranks candidate services
│   ├── tools.py                    read tools: alerts, metrics, logs, changes, past incidents, knowledge, graph
│   ├── executor.py                 small worker pool that bounds blocking tool calls
│   ├── security.py                 tool policy, budgets, confirmation, append-only audit
│   ├── memory.py                   local memory of validated report summaries
│   ├── quarantine.py               tool-free extraction of untrusted logs (injection defence)
│   ├── redteam.py                  offline adversarial probes against the boundaries
│   ├── mcp_server.py               observation tools over MCP stdio
│   ├── mcp_oauth.py                offline OAuth demonstration for MCP
│   ├── a2a_server.py               the investigator over A2A, with an agent card
│   ├── a2a_lifecycle.py            offline A2A task lifecycle demonstration
│   ├── evaluation.py               scores investigations against answer keys
│   ├── evaluation_dataset.py       versioned evaluation manifest
│   ├── eval_workshop.py            five offline steps to design an evaluation
│   ├── fingerprint.py              identifier of the inputs that shape behaviour
│   ├── feedback.py                 private feedback and offline preference pairs
│   ├── cost.py                     offline cost scenarios from the LiteLLM price map
│   ├── bench.py                    streamed generation benchmark
│   ├── doctor.py                   hardware and accelerator probes, profile advice
│   ├── tracing.py                  opt-in, content-free OpenTelemetry spans
│   ├── scaffold.py                 generator of a new read-only agent project
│   ├── agent_factory.py            offline simulation of an agent factory
│   ├── observability/              where observations come from
│   │   ├── base.py                 the single interface every source implements
│   │   ├── replay.py               recorded incident on disk: no network, no cost
│   │   ├── prometheus.py, loki.py  live read-only connectors
│   │   ├── http.py                 shared HTTP handling and timeouts
│   │   ├── changes.py              optional explicit change records
│   │   └── composite.py            combines several sources
│   ├── knowledge/                  background knowledge
│   │   ├── embeddings.py           offline hash or LiteLLM embeddings
│   │   ├── index.py                persistent flat cosine index
│   │   ├── retrieval.py            BM25, rank fusion, reranking
│   │   ├── graph.py                service dependency graph traversal
│   │   ├── living.py               approved postmortems and freshness
│   │   └── evaluation.py           recall@5 and MRR@5 on labelled questions
│   ├── prompts/investigator.md     the agent's instruction
│   ├── skills/                     investigation methods: latency, errors-5xx
│   ├── scaffold_templates/         templates used by new-agent
│   ├── evals/threshold.yaml        release threshold
│   └── data/                       fictional data shipped with the package
│       ├── profiles.yaml           model profiles
│       ├── incidents/              recorded incidents with expected answers
│       ├── knowledge/              runbooks, postmortems, graph, retrieval questions
│       └── eval/                   evaluation dataset and its datasheet
├── apps/
│   ├── investigator/               entry for the ADK web UI (adk web apps)
│   └── oncall_assistant/           A2A client that delegates and validates the report
├── ateliers/                       47 French workshops, one per course chapter
├── deploy/
│   ├── litellm/config.yaml         gateway routing and fallback
│   ├── k8s/                        Deployment, Service, NetworkPolicy
│   └── cloudrun/service.yaml       Cloud Run example
├── docs/                           architecture, getting started, limits, reviews, decisions
├── examples/reports/               valid and invalid reports for validate
├── scripts/demo.sh, demo.py        offline scripted demonstration
├── tests/                          offline contract and integration tests, HTTP recordings
├── .github/workflows/ci.yml        CI gates, image build, publication on tags
├── Dockerfile                      non-root container image
├── docker-compose.otel.yaml        local Jaeger for traces
├── catalog-info.yaml               agent registry and governance entry
├── .env.example                    the variables to copy into .env
└── CHANGELOG.md, BEHAVIOR_CHANGELOG.md, SECURITY.md, CONTRIBUTING.md
```

## License

[Apache 2.0](LICENSE).
