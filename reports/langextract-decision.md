# LangExtract step 6 comparison and decision

The [saved LangExtract run](holdback-langextract-2026-12-25.json) used the same frozen `data/holdback.jsonl` file (SHA-256 `972f67521a1d8560b71ae28bf8e47fdae9ce7d9cd2ac77cecdd4135e6454c0a9`) and the same `gpt-5.4-mini-2026-03-17` snapshot as the [LangSmith LangChain baseline](holdback-langsmith-2026-12-25.json). Only extraction changed. The coded placement rules, fixed profile schema, explanation step, and four scoring functions were reused. No held-back case was used to tune prompts, examples, rules, or labels.

| Measure | LangChain baseline | LangExtract |
| --- | ---: | ---: |
| Valid evidence-backed profiles | 20/20 | 18/20 |
| Exact fact profiles | 17/20 | 15/20 |
| Status matches | 20/20 | 17/20 |
| Target matches | 20/20 | 17/20 |

LangExtract returned exact fields for 15 cases. The five non-exact cases were:

| Case | Difference or failure |
| --- | --- |
| H03 | `container_ready=true` expected, `null` extracted. Ready status and VM target still matched. |
| H07 | `container_ready=true` expected, `null` extracted. Expected and actual status were both `needs_information`, with no target. The reference label is ambiguous, as noted in the baseline. |
| H10 | `workload_type=database` expected, `null` extracted. Expected `ready` / Azure SQL; actual `needs_information` / no target. |
| H11 | A fact lacked an exact source location, so the adapter rejected the profile. Expected `workload_type=database`, `database_engine=postgresql`, and `ready` / PostgreSQL; actual `error` / no target. |
| H18 | Duplicate or unknown fact output could not fit the fixed schema, so the adapter rejected the profile. Expected `workload_type=application`, `container_ready=true`, `database_engine=sql_server`, and `conflict` / no target; actual `error` / no target. An error does not count as a target match. |

The adapter rejects unlocated or mismatched source spans instead of guessing positions. H11 and H18 therefore count as failures, not correct abstentions. Every present accepted fact has a source quote and matching character offsets. The live run used the pinned OpenAI model once per document for extraction, with the existing explainer called only when coded rules found a ready target. These are synthetic cases and a small sample.

## Decision: drop as the default extractor

Keep LangChain as the default extraction path. LangExtract remains an opt-in implementation for learning and future comparison, but this frozen run is below the step 3 acceptance baseline: 15/20 versus 17/20 exact profiles, 17/20 versus 20/20 matching statuses, and 17/20 versus 20/20 matching targets. The project should not replace its default or claim step 6 accuracy parity. A future iteration may investigate generic adapter failures using tuning data or new development cases, then evaluate once on a newly frozen held-back set; these 20 cases must not guide changes.

Run locally with the same pinned dependencies and ignored `.env`:

```bash
uv sync --locked
uv run --locked --env-file .env python analyze.py --extractor langextract intake.txt
uv run --locked --env-file .env python workflow_cli.py --extractor langextract start intake.txt
uv run --locked --env-file .env python evaluate_langextract.py --output langextract-result.json
```

The evaluator hashes and counts the frozen file against `data/manifest.json` before any model call. It writes a local ignored JSON report; the saved report above records the first run. Each live run makes OpenAI API calls and may incur charges. Use `--extractor langextract` on each workflow command that may resume extraction; the default remains `langchain`.
