# Extraction prompt change: containers and contradictions

Date: 2026-12-26. Model: `gpt-5.4-mini-2026-03-17`. All documents are synthetic.

## Change

`EXTRACT_SYSTEM` now counts an application that already runs in containers as container-ready, but not containers that belong to another system or are only a plan or question. It also tells the model to report every fact stated about the workload, even when facts contradict each other. The coded conflict rules need both facts to raise a conflict. No placement rule, dataset, or label changed.

## Results

| Run | Exact profiles | Statuses | Targets |
| --- | --- | --- | --- |
| [Tuning, old prompt](tuning-langchain-2026-12-26.json) | 8/10 | 9/10 | 9/10 |
| [Tuning, final prompt](tuning-langchain-2026-12-26-container-rule.json) | 10/10 | 10/10 | 10/10 |
| [Held-back, old prompt](holdback-langsmith-2026-12-25.json) | 17/20 | 20/20 | 20/20 |
| [Held-back, container wording only (rejected)](holdback-langsmith-2026-12-26-container-rule.json) | 18/20 | 19/20 | 19/20 |
| [Held-back, final prompt](holdback-langsmith-2026-12-26-conflict-rule.json) | 18/20 | 20/20 | 20/20 |

With the final prompt, H09 (`workload_type` null) and H18 (`workload_type` database) remain field misses, as before. H07 now matches.

## Why the first wording was rejected

It recommended Azure SQL for H18 instead of flagging the conflict. In ten repeats of H18, the old prompt flagged the conflict 6 times, the container wording alone once, and the final prompt 10 times. The old prompt's 20/20 therefore included some luck.

On six new, subtly contradictory documents run five times each, the old prompt gave a wrong confident target in 9 of 30 runs and the final prompt in none. The final prompt flagged 24 of 30 as conflicts; the rest asked for information or stopped with an error.

## Limits

- **The held-back set is no longer fully independent.** H18's result prompted the contradiction instruction, although the instruction was tested on separate documents before H18 was repeated. H18 was repeated for diagnosis. Use new cases for the next unbiased score.
- An application or cache that merely mentions another system's database can still be flagged as a conflict. The old prompt did this too. It causes an extra question, not a wrong target.
- The new test documents and repeat counts came from session scripts that are not saved in this repository.
- The Langfuse and LangExtract comparisons used the old prompt, so they are not directly comparable with the final run.

## Follow-up: two values for one fact

Added later on 2026-12-26, after the results above. A form could name two database engines while the model reported only one, giving a confident target. The model now lists such facts under `contradictions` with quotes, the code checks each quote and raises a conflict, and facts about other systems are left out. An architect's answer is sent to the model as a separate message, so text in a form that imitates a clarification has no authority.

- Tuning: [10 of 10](tuning-langchain-2026-12-26-contradictions.json) on fields, statuses, and targets.
- 28 synthetic documents, four runs each: 111 of 112 correct. The one miss stopped with an error. These documents were used to develop the wording, so this is not an unbiased score. They include the false conflicts listed under Limits, which passed.
- The second held-back set was run once with this wording; see below.
- The optional LangExtract adapter does not have the contradiction or separate-message changes.

## Second held-back set, first run

`data/holdback-v2.jsonl` was run once on 2026-12-26 with the code in commit `53e6d2b`. The [saved report](holdback-v2-langsmith-2026-12-26.json) was checked against the hash-locked cases.

| Valid profiles | Exact profiles | Statuses | Targets |
| --- | --- | --- | --- |
| 19/20 | 17/20 | 16/20 | 18/20 |

No case received a wrong target. The four misses:

- **V02** and **V03**: an application that uses another system's Redis cache or SQL Server database was flagged as a conflict. V03 should have been VM.
- **V08**: the facts were right, but an abandoned container trial was also reported as a contradiction.
- **V19**: a form with no workload facts ended in an extraction error instead of a question. The trace shows why: the model correctly left `workload_type` empty but quoted "What the workload does was left blank" as evidence, and the schema rejects evidence for an empty fact. Fixed later on 2026-12-26 by ignoring such quotes. In 30 repeat runs of V19 and two similar forms, all asked for the workload type, including five with such a quote. The saved score above is unchanged.

This is below the first set's 20/20 statuses and targets, but the sets differ and this one targets known weak points. Claude wrote both the prompt and these cases, so the score is not fully independent. The V19 fix responds to this set, so later scores on it are no longer unbiased.
