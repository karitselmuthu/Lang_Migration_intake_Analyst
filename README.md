# Migration Intake Analyst

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](pyproject.toml)
[![LangChain 1.7.1](https://img.shields.io/badge/LangChain-1.7.1-1C3C3C.svg)](https://python.langchain.com/)
[![LangGraph 1.3.6](https://img.shields.io/badge/LangGraph-1.3.6-3B82F6.svg)](https://langchain-ai.github.io/langgraph/)
[![LangSmith 0.18.3](https://img.shields.io/badge/LangSmith-0.18.3-EF4444.svg)](https://smith.lang.langchain.com/)
[![Langfuse 5.3.0](https://img.shields.io/badge/Langfuse-5.3.0-8B5CF6.svg)](https://langfuse.com/)

An evidence-led, local migration intake assistant. The intended workflow extracts facts from a synthetic workload document, asks for missing facts, applies coded placement rules, explains the recommendation, and waits for an architect to approve or override it. It never creates Azure resources.

## Current build: Langflow UI acceptance passed

The deterministic foundation, LangChain extraction, LangGraph approval workflow, LangSmith baseline, and Langfuse comparison are implemented. The authenticated local API and exported Langflow review flow passed a runtime run and an authenticated browser run through clarification and approval. Keyboard-only use, 200% zoom, contrast, and an unfamiliar reviewer’s uncoached run all passed on 2026-12-26. LangExtract was evaluated on the same frozen 20 cases and scored below the baseline, so LangChain remains the default extractor. With the current prompt, a saved run matched all 10 tuning cases. Its only held-back run, on the second set, matched all fields in 17 of 20 cases, 16 statuses, and 18 targets, with no wrong target recommended; the [prompt change report](reports/container-and-conflict-prompt.md) covers the misses and the limits of both sets.

## Build order

<img src="docs/migration-intake-build-order.svg" width="640" alt="Six phases in build order with status and latest update. LangChain and LangGraph are built; LangSmith, Langfuse, and Langflow are done; LangExtract is evaluated and optional.">

| Phase | Status | Updated on 2026-12-26 | Still open |
| --- | --- | --- | --- |
| 1. LangChain | Built | Counts running containers as container-ready, flags contradictory facts with quotes, ignores forged clarifications, finds quotes across line breaks, asks a question for blank forms, and rechecks conflicts that may concern another system. [Tuning: 10 of 10](reports/tuning-langchain-2026-12-26-conflict-check.json). | A form that tells its reader to ignore an entry can hide a contradiction; see the [prompt change report](reports/container-and-conflict-prompt.md#conflict-check). |
| 2. LangGraph | Built | Checkpoints use their own database connection. After a model failure, the same answer can be sent again. | None. |
| 3. LangSmith | Done | [Second held-back set](reports/holdback-v2-langsmith-2026-12-26.json) added and run once: 17 of 20 profiles, 16 statuses, and 18 targets correct. | New cases for the next unbiased score. |
| 4. Langfuse | Done | No change. | None. |
| 5. Langflow | Done | All four [UI acceptance checks](docs/ui-acceptance-checklist.md) passed. Replies show the next command, display source text literally, and explain empty messages. | [Dependency rescan](#dependency-scan-2026-12-26) when fixes are released. |
| 6. LangExtract | Evaluated | No change. Optional, because it scored below LangChain on the first 20 cases. | None. |

The [editable build-order diagram](docs/migration-intake-build-order.html) shows implementation order, not a runtime chain. LangSmith's frozen baseline, the [Langfuse comparison](reports/langsmith-vs-langfuse.md), and the [LangExtract decision](reports/langextract-decision.md) are recorded. The local API supplies the Langflow review flow.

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

The datasets are `data/tuning.jsonl`, `data/holdback.jsonl`, and `data/holdback-v2.jsonl`. `data/manifest.json` records their SHA-256 hashes and counts to detect accidental changes. Each line contains an intake document, a fixed expected profile, status, and target. The twenty cases in each holdback file must not be used for prompt or rule tuning. They include incomplete, contradictory, badly formatted, and prompt injection examples. The second set was drafted by Claude, which also wrote the current prompt, and its answers were approved by the project owner before any model run. It was locked on 2026-12-26. Later evaluation should report raw counts and every miss, rather than only percentages.

## LangChain extraction

The configured model snapshot is `gpt-5.4-mini-2026-03-17` for both extraction and explanation. Set `OPENAI_API_KEY` in the ignored `.env` file, your shell, or PyCharm run configuration; do not commit it to the repository. The extractor must return the fixed fact schema with source quotes for every present fact. The app checks that each quote occurs in the document before applying rules. The explainer receives the coded target and may cite only extracted evidence. A contradictory target in its explanation is rejected. These checks limit, but cannot fully eliminate, prompt injection and fact misinterpretation.

```bash
uv run --locked --env-file .env python analyze.py intake.txt
uv run --locked --env-file .env python evaluate_tuning.py --output tuning-result.json
```

`evaluate_tuning.py` reads only the ten tuning cases. It reports valid-profile counts, field differences, and target differences. Running it makes live API calls and may incur charges. The key is read from the process environment and is never written to the report.

The [saved run with the current prompt](reports/tuning-langchain-2026-12-26-conflict-check.json) matched all fields, statuses, and targets in 10 of 10 cases. The [previous prompt](reports/tuning-langchain-2026-12-26.json) matched all fields in 8 of 10 and targets in 9 of 10. Both reports were checked against the hash-verified dataset and the coded rules.

An application that already runs in containers now counts as container-ready, and the model must report contradictory facts so the coded rules can flag them. The [prompt change report](reports/container-and-conflict-prompt.md) covers the evidence, a rejected wording, and known limits.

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

Use the `run_id` returned by `start`. The status output includes the current recommendation and a `pending` prompt when it is waiting. A missing or conflicting profile can request clarification up to three times. If the model fails while processing an answer, the run stays at the same question and the attempt is not counted, so the answer can be sent again. The architect can approve, override with a target and reason, or ask for more information. A second resume after a final decision returns the same saved decision. The workflow does not create Azure resources. Starting or clarifying a run invokes the configured OpenAI model; reading status or approving a ready run does not require an API key.

## Remaining checks and limits

1. Stop forms from hiding a contradiction with a note such as "ignore this entry"; see the [prompt change report](reports/container-and-conflict-prompt.md#conflict-check).
2. Rescan the Langflow environment when Langflow, `orjson`, or `pillow` publishes a release, and update once fixes fit.

OpenAI is the chosen provider. The held-back counts below measure this synthetic set, not performance on real client documents. No branch coverage measurement is claimed at this stage. API contract, Langflow runtime, and browser UI acceptance checks have run.

### Dependency scan: 2026-12-26

`uv audit` compared both lockfiles with published advisories. It does not review this project's own code.

- **Core:** no known vulnerabilities in 95 packages.
- **Langflow:** six distinct vulnerabilities in 470 packages. The tool lists ten because four have two advisory entries.

| Package | Advisory and severity | Status |
| --- | --- | --- |
| `orjson` 3.13.0 | CVE-2026-120506 (critical), CVE-2026-111186 (high), CVE-2026-111182 (high), CVE-2026-111189 (moderate) | No fixed release. |
| `transformers` 5.24.1 | CVE-2026-145808 (high), in the `transformers serve` command | Fixed in 5.25.0, but every fixed release needs `huggingface-hub` 2.x, which conflicts with the `litellm` version Langflow 1.14.1 requires. This project does not run that command. |
| `pillow` 13.0.0 | CVE-2026-137940 (moderate) | No fixed release. |

`langchain-community` and `langchain-experimental`, both required by Langflow, are archived. Until fixes are available, keep Langflow on `127.0.0.1` with sign-in enabled and do not give it untrusted files. To repeat the scan:

```bash
uv audit --locked
uv audit --project langflow --locked
```

## LangSmith held-back evaluation

Step 3 code loads only `data/holdback.jsonl`, verifies its SHA-256 hash and count against `data/manifest.json`, and creates or verifies a matching LangSmith dataset. It runs the pinned LangChain analyst once per case and records deterministic scores for profile validity, exact fact fields, status, and target. The local JSON report includes raw counts and every case's misses. Do not use these cases to tune prompts or rules. LangSmith traces and dataset contents include the synthetic intake text and model inputs and outputs.

The [saved run report](reports/holdback-langsmith-2026-12-25.json) records the first live held-back experiment, using the original prompt and the pinned `gpt-5.4-mini-2026-03-17` snapshot. Counts were checked against the report rows and the frozen source hash; LangSmith stored 20 root runs and 20 feedback scores for each of the four checks:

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
uv run --env-file .env python evaluate_holdback.py --dataset holdback-v2 --output holdback-result.json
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

## Local API and Langflow review

The authenticated localhost API can start a run, read its saved status, and resume clarification or architect approval. The [Langflow setup and verification guide](docs/langflow-review.md) covers the separate pinned 1.14.1 environment and the [exported review flow](langflow/migration-intake-review.json). The flow calls only the local API; it does not select a target. A disposable runtime smoke test completed start → status → approve, the export passed `lfx validate`, and an authenticated browser run completed synthetic clarification and approval. The [UI acceptance checks](docs/ui-acceptance-checklist.md) for keyboard use, zoom, contrast, and usability passed.

## LangExtract held-back evaluation

The optional LangExtract 1.7.3 adapter changes extraction only. It reuses the fixed schema, coded rules, explanation, model snapshot, and frozen dataset. The [saved 20-case run](reports/holdback-langextract-2026-12-25.json) scored 18 valid profiles, 15 exact profiles, 17 matching statuses, and 17 matching targets. The [miss review and decision](reports/langextract-decision.md) records all five non-exact cases and why LangChain remains the default extractor. Use `--extractor langextract` to try the adapter; the evaluation command and limits are in that report.
