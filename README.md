# Migration Intake Analyst

An evidence-led, local migration intake assistant. The intended workflow extracts facts from a synthetic workload document, asks for missing facts, applies coded placement rules, explains the recommendation, and waits for an architect to approve or override it. It never creates Azure resources.

## Current build: step 1 in progress

The deterministic foundation is implemented. It has a strict profile schema, placement rules, ten tuning documents, and twenty held-back documents with fixed expected profiles and outcomes. The LangChain extraction and explanation pipeline is implemented and covered by fake-model tests. The live ten-document exit check remains pending because the OpenAI key is not configured in this environment. Later phases from the project description are not implemented yet. No approval or decision recording exists yet.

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

Host OS control takes priority over container readiness. A value of `null` means unknown, not false. Each recommendation includes a rule ID. The model in later phases may extract and explain facts, but it must never select a target.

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

## Planned phases and limits

1. Complete the live LangChain tuning check with the pinned model.
2. LangGraph clarification, durable approval pause, and decision recording.
3. LangSmith evaluation against the held-back cases.
4. Langfuse tracing of the same runs and a written comparison.
5. Authenticated local API and Langflow review flow in a separate pinned environment.
6. LangExtract replacement of extraction only, followed by the same evaluation.

OpenAI is the chosen provider. The approval screen proposal is Langflow first. No live model accuracy, security scan, branch coverage measurement, or interface test is claimed at this stage. Synthetic documents cannot establish performance on real client documents.
