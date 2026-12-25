# Migration Intake Analyst

An evidence-led, local migration intake assistant. The intended workflow extracts facts from a synthetic workload document, asks for missing facts, applies coded placement rules, explains the recommendation, and waits for an architect to approve or override it. It never creates Azure resources.

## Current build: step 2

The deterministic foundation and LangChain extraction pipeline are implemented. The LangGraph workflow now persists a run, asks for missing facts, pauses for architect approval, and records one approved or overridden decision. Its restart behavior is covered by disk-backed tests. A tuning report was summarized as 10 of 10 valid profiles with matching expected fields and targets; the saved report is not in this repository, so that result has not been independently verified here. LangSmith, Langfuse, the API, Langflow, and LangExtract remain later phases.

## Build order

![Six-phase build order: LangChain and LangGraph built, LangSmith next, then Langfuse, Langflow, and LangExtract planned](docs/migration-intake-build-order.svg)

The [editable build-order diagram](docs/migration-intake-build-order.html) shows implementation order, not a runtime chain. LangSmith is the next phase: evaluate the 20 held-back cases. Langfuse then traces the same runs for comparison. A local API precedes the Langflow review flow. LangExtract later replaces only extraction and is evaluated against the same held-back set.

## Workflow diagram

![Migration intake review lifecycle: submitted document, evidence-backed profile, coded placement rules, clarification and approval waits, and recorded or failed outcomes](docs/migration-intake-lifecycle.svg)

The diagram shows the implemented step 2 path. LangGraph checkpoints both waits in SQLite; the model extracts and explains facts, while coded rules choose the target. The [editable HTML diagram](docs/migration-intake-lifecycle.html) uses the diagram-design skill's default style. The README SVG uses system font fallbacks for portable rendering.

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

The configured model snapshot is `gpt-5.4-mini-2026-03-17` for both extraction and explanation. Set `OPENAI_API_KEY` in your shell or PyCharm run configuration; do not commit it to the repository. The extractor must return the fixed fact schema with source quotes for every present fact. The app checks that each quote occurs in the document before applying rules. The explainer receives the coded target and may cite only extracted evidence. A contradictory target in its explanation is rejected. These checks limit, but cannot fully eliminate, prompt injection and fact misinterpretation.

```bash
export OPENAI_API_KEY='your-key-here'
uv run python analyze.py intake.txt
uv run python evaluate_tuning.py --output tuning-result.json
```

`evaluate_tuning.py` reads only the ten tuning cases. It reports valid-profile counts, field differences, and target differences. Running it makes live API calls and may incur charges. The key is read from the process environment and is never written to the report.

## Durable approval workflow

Each command below opens the same local SQLite state directory and closes it after the command. File permissions block other OS users from reading the directory, database, signing key, and integrity signature. Changed database bytes are rejected on reopen. Only one process may open the state directory at a time. The signature detects accidental edits; it is not a defense against an attacker running as the same user.

```bash
uv run python workflow_cli.py start intake.txt
uv run python workflow_cli.py status RUN_ID
uv run python workflow_cli.py respond RUN_ID '{"information":"Engine: PostgreSQL"}'
uv run python workflow_cli.py respond RUN_ID '{"action":"approve"}'
uv run python workflow_cli.py respond RUN_ID '{"action":"override","target":"VM","reason":"Vendor support requires it"}'
uv run python workflow_cli.py respond RUN_ID '{"action":"request_information","question":"Who owns the service?"}'
```

Use the `run_id` returned by `start`. The status output includes the current recommendation and a `pending` prompt when it is waiting. A missing or conflicting profile can request clarification up to three times. The architect can approve, override with a target and reason, or ask for more information. A second resume after a final decision returns the same saved decision. The workflow does not create Azure resources. Starting or clarifying a run invokes the configured OpenAI model; reading status or approving a ready run does not require an API key.

## Planned phases and limits

1. Save and independently verify the live LangChain tuning report with the pinned model.
2. Run the LangSmith evaluation against the held-back cases and save its report.
3. Langfuse tracing of the same runs and a written comparison.
4. Authenticated local API and Langflow review flow in a separate pinned environment.
5. LangExtract replacement of extraction only, followed by the same evaluation.

OpenAI is the chosen provider. The approval screen proposal is Langflow first. No independently verified live model accuracy, dependency security scan, branch coverage measurement, or interface test is claimed at this stage. Synthetic documents cannot establish performance on real client documents.

## LangSmith held-back evaluation

Step 3 code loads only `data/holdback.jsonl`, verifies its SHA-256 hash and count against `data/manifest.json`, and creates or verifies a matching LangSmith dataset. It runs the pinned LangChain analyst once per case and records deterministic scores for profile validity, exact fact fields, status, and target. The local JSON report includes raw counts and every case's misses. Do not use these cases to tune prompts or rules. LangSmith traces and dataset contents include the synthetic intake text and model inputs and outputs.

```bash
uv run --env-file .env python evaluate_holdback.py --output holdback-result.json
```

The ignored `.env` file needs nonempty `OPENAI_API_KEY` and `LANGSMITH_API_KEY` entries plus `LANGSMITH_TRACING=true`. The report is ignored by Git. This command makes live OpenAI and LangSmith API calls and may incur charges. The held-back run has not been executed in this repository session because the LangSmith key is not configured here; no held-back accuracy is claimed.
