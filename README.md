# Migration Intake Analyst

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](pyproject.toml)
[![LangChain 1.7.1](https://img.shields.io/badge/LangChain-1.7.1-1C3C3C.svg)](https://python.langchain.com/)
[![LangGraph 1.3.6](https://img.shields.io/badge/LangGraph-1.3.6-3B82F6.svg)](https://langchain-ai.github.io/langgraph/)
[![LangSmith 0.18.3](https://img.shields.io/badge/LangSmith-0.18.3-EF4444.svg)](https://smith.lang.langchain.com/)
[![Langfuse 5.3.0](https://img.shields.io/badge/Langfuse-5.3.0-8B5CF6.svg)](https://langfuse.com/)

An evidence-led, local migration intake assistant. The intended workflow extracts facts from a synthetic workload document, asks for missing facts, applies coded placement rules, explains the recommendation, and waits for an architect to approve or override it. It never creates Azure resources.

## Current build: step 4 complete

The deterministic foundation and LangChain extraction pipeline are implemented. The LangGraph workflow persists a run, asks for missing facts, pauses for architect approval, and records one approved or overridden decision. Its restart behavior is covered by disk-backed tests. A tuning report was summarized as 10 of 10 valid profiles with matching expected fields and targets; the saved tuning report is not in this repository, so that result has not been independently verified here. LangSmith tracing, held-back scoring, trace redaction, and failure testing are complete. Langfuse tracing and a live comparison on the same 20 frozen cases are complete. Both runs matched 17 exact profiles, 20 statuses, and 20 targets; the same three field misses remain. The API, Langflow, and LangExtract remain later phases.

## Build order

![Six-phase build order: LangChain, LangGraph, LangSmith, and Langfuse complete; Langflow next and LangExtract planned](docs/migration-intake-build-order.svg)

The [editable build-order diagram](docs/migration-intake-build-order.html) shows implementation order, not a runtime chain. LangSmith's frozen baseline and the [Langfuse comparison](reports/langsmith-vs-langfuse.md) are recorded. A local API precedes the Langflow review flow. LangExtract later replaces only extraction and is evaluated against the same held-back set.

## Workflow diagram

![Migration intake review lifecycle: submitted document, evidence-backed profile, coded placement rules, clarification and approval waits, and recorded or failed outcomes](docs/migration-intake-lifecycle.svg)

The diagram shows the implemented step 2 path. LangGraph checkpoints both waits in SQLite; the model extracts and explains facts, while coded rules choose the target. The [editable HTML diagram](docs/migration-intake-lifecycle.html) uses the diagram-design skill's default style. The README SVG uses system font fallbacks for portable rendering.

## From evidence to decision

![Six-stage learner map: intake text, model-extracted fact profile, code-checked evidence, coded placement target, model explanation, and architect decision](docs/migration-intake-evidence-to-decision.svg)

The [editable learner diagram](docs/migration-intake-evidence-to-decision.html) follows one illustrative synthetic intake. Source quotes support extracted facts; code verifies the evidence and selects the target; the model explains that fixed choice; an architect approves or overrides it. If a required fact is unknown, the workflow asks for more information before placement. The detailed placement branches remain in the rules table below.

## Rules

| Facts | Outcome |
| --- | --- |
| Application, container ready, no host OS control | AKS |
| Application requiring host OS control, or not container ready | VM |
| SQL Server database | Azure SQL |
| PostgreSQL database | PostgreSQL |
| Redis cache | Azure Redis |
| Required fact missing | Ask for that fact |
| Facts from incompatible workload categories | Conflict; ask for clarification |
| Other database or cache engine | Unsupported; no target |

Host OS control takes priority over container readiness. A value of `null` means unknown, not false. Each recommendation includes a rule ID. The model extracts and explains facts, but it never selects a target.

## Profile schema

`workload_type`: `application`, `database`, `cache`, or `null`.

`container_ready` and `requires_os_control`: boolean or `null`, for applications only.

`database_engine`: `sql_server`, `postgresql`, `other`, or `null`, for databases only.

`cache_engine`: `redis`, `other`, or `null`, for caches only.

`evidence`: optional mapping from fact names to `{ "quote": string, "start": integer|null, "end": integer|null }`. When offsets are present, the quote must match the exact source span. This field is present now so a later extraction tool can add located evidence without changing the profile shape.

## Run locally

Python 3.12 is required. The pinned LangChain dependencies are in `uv.lock`.

```bash
uv sync --locked
uv run python -m unittest discover -s tests -v
uv run python main.py profile.json
```

`profile.json` contains a structured profile, for example:

```json
{"workload_type":"application","container_ready":true,"requires_os_control":false}
```

The datasets are `data/tuning.jsonl` and `data/holdback.jsonl`. `data/manifest.json` records their SHA-256 hashes and counts to detect accidental changes. Each line contains an intake document, a fixed expected profile, status, and target. The twenty holdback cases must not be used for prompt or rule tuning. They include incomplete, contradictory, badly formatted, and prompt injection examples. Later evaluation should report raw counts and every miss, rather than only percentages.

## LangChain extraction

The configured model snapshot is `gpt-5.4-mini-2026-03-17` for both extraction and explanation. Set `OPENAI_API_KEY` in the ignored `.env` file, your shell, or PyCharm run configuration; do not commit it to the repository. The extractor must return the fixed fact schema with source quotes for every present fact. The app checks that each quote occurs in the document before applying rules. The explainer receives the coded target and may cite only extracted evidence. A contradictory target in its explanation is rejected. These checks limit, but cannot fully eliminate, prompt injection and fact misinterpretation.

```bash
uv run --locked --env-file .env python analyze.py intake.txt
uv run --locked --env-file .env python evaluate_tuning.py --output tuning-result.json
```

`evaluate_tuning.py` reads only the ten tuning cases. It reports valid-profile counts, field differences, and target differences. Running it makes live API calls and may incur charges. The key is read from the process environment and is never written to the report.

## Durable approval workflow

Each command below opens the same local SQLite state directory and closes it after the command. File permissions block other OS users from reading the directory, database, signing key, and integrity signature. Changed database bytes are rejected on reopen. Only one process may open the state directory at a time. The signature detects accidental edits; it is not a defense against an attacker running as the same user.

```bash
uv run --locked --env-file .env python workflow_cli.py start intake.txt
uv run --locked --env-file .env python workflow_cli.py status RUN_ID
uv run --locked --env-file .env python workflow_cli.py respond RUN_ID '{"information":"Engine: PostgreSQL"}'
uv run --locked --env-file .env python workflow_cli.py respond RUN_ID '{"action":"approve"}'
uv run --locked --env-file .env python workflow_cli.py respond RUN_ID '{"action":"override","target":"VM","reason":"Vendor support requires it"}'
uv run --locked --env-file .env python workflow_cli.py respond RUN_ID '{"action":"request_information","question":"Who owns the service?"}'
```

Use the `run_id` returned by `start`. The status output includes the current recommendation and a `pending` prompt when it is waiting. A missing or conflicting profile can request clarification up to three times. The architect can approve, override with a target and reason, or ask for more information. A second resume after a final decision returns the same saved decision. The workflow does not create Azure resources. Starting or clarifying a run invokes the configured OpenAI model; reading status or approving a ready run does not require an API key.

## Planned phases and limits

1. Save and independently verify the live LangChain tuning report with the pinned model.
2. Authenticated local API and Langflow review flow in a separate pinned environment.
3. LangExtract replacement of extraction only, followed by the same evaluation.

OpenAI is the chosen provider. The approval screen proposal is Langflow first. The held-back counts below measure this synthetic set, not performance on real client documents. No dependency security scan, branch coverage measurement, or interface test is claimed at this stage.

## LangSmith held-back evaluation

Step 3 code loads only `data/holdback.jsonl`, verifies its SHA-256 hash and count against `data/manifest.json`, and creates or verifies a matching LangSmith dataset. It runs the pinned LangChain analyst once per case and records deterministic scores for profile validity, exact fact fields, status, and target. The local JSON report includes raw counts and every case's misses. Do not use these cases to tune prompts or rules. LangSmith traces and dataset contents include the synthetic intake text and model inputs and outputs.

The [saved run report](reports/holdback-langsmith-2026-12-25.json) records the first live held-back experiment with the pinned `gpt-5.4-mini-2026-03-17` snapshot. Counts were checked against the report rows and the frozen source hash; LangSmith stored 20 root runs and 20 feedback scores for each of the four checks:

| Check | Matched | Total |
| --- | ---: | ---: |
| Valid profiles with evidence for present facts | 20 | 20 |
| Exact fact fields | 17 | 20 |
| Status | 20 | 20 |
| Target, including expected no-target cases | 20 | 20 |

Nine cases expected a placement target; eleven expected no target. H07 missed `container_ready` (`true` expected, `null` extracted); H09 missed `workload_type` (`application` expected, `null` extracted); H18 classified `workload_type` as `database` instead of `application` while still returning the expected conflict status. The [baseline and miss review](reports/langsmith-baseline.md) records the per-field counts, the H07 reference ambiguity, and the acceptance mark for later steps. No prompt, rule, or frozen label was changed after viewing these held-back cases.

Application traces now hide inputs, outputs, and metadata before upload and redact free-text trace errors. A local payload test and a remote synthetic smoke trace found no fake name, email, or key markers in the stored trace. An outage test confirmed that analysis and architect approval still complete when LangSmith writes fail. Trace structure and timing remain available; raw intake text and model responses are intentionally absent from future application traces. This does not redact the separate frozen synthetic dataset uploaded for evaluation.

```bash
uv run --env-file .env python evaluate_holdback.py --output holdback-result.json
```

The ignored `.env` file needs nonempty `OPENAI_API_KEY` and `LANGSMITH_API_KEY` entries, `LANGSMITH_TRACING=true`, and the endpoint for the key's region. The local `holdback-result.json` is ignored by Git; the saved run report above is tracked. This command makes live OpenAI and LangSmith API calls and may incur charges.

## Langfuse held-back comparison

Langfuse 5.3.0 is pinned in the core environment. The analyst's LangChain calls and the LangGraph workflow use a Langfuse callback when credentials are configured. A client-side OpenTelemetry mask removes free-text trace attributes before export while preserving experiment IDs, model names, and token and cost fields. A callback failure does not stop the approval workflow. The Langfuse experiment loads the same hash-checked `data/holdback.jsonl` file as LangSmith and uses the same deterministic scoring functions. It did not change the model, prompts, rules, or frozen answers.

The [saved Langfuse run](reports/holdback-langfuse-2026-12-25.json) returned 20 valid profiles, 17 exact fact profiles, 20 matching statuses, and 20 matching targets. H07, H09, and H18 had the same field misses as LangSmith. The [written comparison](reports/langsmith-vs-langfuse.md) covers setup, trace detail, evaluation, cost visibility, and data control. LangSmith remains the primary held-back evaluation record for the next phase; the Langfuse integration remains available.

Add `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and your project's regional `LANGFUSE_BASE_URL` to the ignored `.env` file. `LANGFUSE_HOST` is accepted as an alias. The checked-in [environment example](.env.example) contains names only. Then run:

```bash
uv run --locked --env-file .env python evaluate_langfuse.py --output langfuse-result.json
```

The local result is ignored by Git. The command authenticates with Langfuse before making any OpenAI calls and may incur API charges. The tracked report above records the completed run.
