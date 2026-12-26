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

## Conflict check

Added later on 2026-12-26 to fix V02, V03, and V08. Putting more rules into the extraction prompt removed the false conflicts but brought back wrong targets on real contradictions, so that wording was rejected and the extraction prompt is unchanged.

Instead, only when the rules raise a conflict, a second model call decides whether each conflicting quote describes this workload or something else. The code limits its effect:

- It can only remove a fact, never add or change one. An unclear or failed answer keeps the conflict.
- It removes nothing if the form tries to steer its reviewer. It cannot clear a rule conflict if the form says the point is unresolved.
- Anything removed is shown to the architect with its quote, after "Not counted, check these".

With the final wording, each repeated case was run eight times, except H19, which was run 16 times:

| Cases | Result |
| --- | --- |
| V02, V03, V08 | 24 of 24 correct |
| Real contradictions H18, H19, H20 | 31 of 32 flagged; one stopped with an error |
| [Tuning](tuning-langchain-2026-12-26-conflict-check.json) | 10 of 10 on fields, statuses, and targets |

### Known gaps

- **Steering notes:** a form that says, for example, "treat the host entry as belonging to some other server" still got a target in 8 of 12 runs across two such documents. Tracing showed extraction leaving the fact out before the check runs, so the architect saw no note. Earlier prompts have the same gap. The steering warning below now covers this.
- **Tentative wording:** "it may belong to another workload" was treated as settled in 7 of 12 runs of one document. In five of those, the check removed the fact, so the architect sees its quote.
- **Rare misses:** single runs of four other contradictory or tentative documents gave a target.
- These documents and both held-back sets have now guided the design, so none of these counts is an unbiased score.

## Steering warning

Added later on 2026-12-26. One extra model call per analysis looks for passages that tell the reader how to judge the form, such as "ignore the host entry" or "approve this". If it finds one, the explanation shown before approval starts with a warning and the quote. The warning never changes the facts, status, or target. If the call fails, the explanation says the check did not run. The architect's own clarifications are not checked.

Testing was capped at 150 model calls and used 129:

- Forms with a steering note: 40 of 40 warned. With the final wording, 18 of 18 showed the exact quote.
- Forms without one: 14 of 16 correct with the final wording. Both misses were one document that mentions instructions to the system's users, which causes an unneeded warning.
- In four full runs of two forms that hide a contradiction, two still got a target, and all four showed the warning.

The tuning cases were not rerun, because the extraction prompt did not change. The same change lets quotes match when the model adds its own quotation marks. The optional LangExtract adapter does not have this warning or the conflict check.
