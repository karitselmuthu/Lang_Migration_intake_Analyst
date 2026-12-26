# LangSmith step 3 baseline and closure

The 20 frozen held-back documents were evaluated with `gpt-5.4-mini-2026-03-17` in the [saved experiment](holdback-langsmith-2026-12-25.json). The source SHA-256 is `972f67521a1d8560b71ae28bf8e47fdae9ce7d9cd2ac77cecdd4135e6454c0a9`. The dataset, prompts, rules, and model snapshot were not changed after the run.

| Measure | Baseline |
| --- | ---: |
| Valid profiles with evidence for every present fact | 20/20 |
| Exact profiles across the five fact fields | 17/20 |
| Status matches | 20/20 |
| Target matches | 20/20 |
| Runs with an error | 0/20 |

Nine cases expected a placement target and eleven expected no target. The 20/20 target count includes correct abstentions. Per-field matches were `workload_type` 18/20, `container_ready` 19/20, `requires_os_control` 20/20, `database_engine` 20/20, and `cache_engine` 20/20.

## Miss review

| Case | Observed difference | Disposition |
| --- | --- | --- |
| H07 | Expected `container_ready=true`; extracted `null`. | The source says container images are available, but does not explicitly say the application can be deployed as a container. This reference label is ambiguous under the extraction instruction. Preserve the frozen label and count the miss. |
| H09 | Expected `workload_type=application`; extracted `null`. | The opening words are "Application intake". Count this as an extraction miss. |
| H18 | Expected `workload_type=application`; extracted `database`. | The document calls itself both an application and a SQL Server database. Count the field miss; the conflict status and no-target outcome matched. |

Do not tune prompts or rules against these 20 documents. Later Langfuse and LangExtract runs should use this same frozen file and model snapshot. The acceptance baseline for later steps is at least 17/20 exact profiles, 20/20 status matches, and 20/20 target matches, unless a lower score has a written reason. Report every new miss, even when the baseline is met. These counts describe synthetic cases only. The extraction prompt changed on 2026-12-26; see the [prompt change report](container-and-conflict-prompt.md).

## Trace checks

- LangSmith stored 20 root runs and 20 scores for each evaluator in the held-back experiment.
- An outage test made trace writes fail while the analyst returned its coded target and the LangGraph approval completed.
- A client-side payload test checked that a fake name, email, and key were absent from the outgoing trace payload. A remote LangSmith smoke trace also confirmed the markers were absent from its stored inputs, outputs, and metadata.
- Future application traces use a private client that hides inputs, outputs, and metadata, and redacts free-text trace errors. The prior held-back experiment contains only the frozen synthetic documents and was created before this trace redaction change.

Step 3 is complete under the project description's exit condition: all 20 held-back documents have field-level comparisons and target scores. The three field misses remain visible in the baseline, without a held-back tuning change.
