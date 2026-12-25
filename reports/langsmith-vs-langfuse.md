# LangSmith and Langfuse: step 4 comparison

Both experiments used the frozen `data/holdback.jsonl` file (SHA-256 `972f67521a1d8560b71ae28bf8e47fdae9ce7d9cd2ac77cecdd4135e6454c0a9`), the `gpt-5.4-mini-2026-03-17` model snapshot, the same analyst, and the same deterministic evaluators. These were separate live model runs, so matching results were checked case by case rather than assumed. The [LangSmith report](holdback-langsmith-2026-12-25.json) and [Langfuse report](holdback-langfuse-2026-12-25.json) preserve their experiment links, trace IDs where available, and per-case outcomes.

| Measure | LangSmith | Langfuse |
| --- | ---: | ---: |
| Cases returned without error | 20/20 | 20/20 |
| Valid evidence-backed profiles | 20/20 | 20/20 |
| Exact fact fields | 17/20 | 17/20 |
| Status matches | 20/20 | 20/20 |
| Target matches, including no target | 20/20 | 20/20 |

The same cases missed the same fields in both runs: H07 `container_ready` (`true` expected, `null` extracted), H09 `workload_type` (`application` expected, `null` extracted), and H18 `workload_type` (`application` expected, `database` extracted). Every observed status and target matched across the two reports. The [LangSmith baseline](langsmith-baseline.md) explains the H07 reference ambiguity. No prompt, rule, label, or frozen case was changed in response to either run. These counts measure synthetic cases, not accuracy on real client documents.

| Dimension | LangSmith | Langfuse |
| --- | --- | --- |
| Setup | API key, regional endpoint, and tracing configuration; a hosted dataset was created or verified against the frozen file. | Public and secret keys plus regional base URL; SDK callback and client-side OpenTelemetry masking; the experiment used local data from the same frozen file. |
| Trace detail | A checked run exposed the chain, model call, timing, and token and cost fields. The evaluation's hosted synthetic dataset retains its inputs and outputs. | All 20 experiment items were visible remotely. A checked trace showed the experiment task, two `ChatOpenAI` generation observations, and four evaluator observations. Its sampled observation inputs and outputs were `null` after masking. |
| Evaluation | Twenty root runs and 20 scores for each of four checks were verified remotely. | Twenty items and four scores per trace were verified remotely. The local report records a unique, nonempty trace ID for each case. |
| Cost visibility | The sampled model run reported token use and total model cost. | The sampled observation API response returned no model, usage, or cost details. Neither local report aggregates spend, so this comparison does not establish a total cost difference. |
| Data control | Application traces hide inputs, outputs, and metadata before upload and redact free-text errors. The separate hosted held-back dataset contains only synthetic intake text. | The client-side span mask removes free-text attributes before export while retaining structural identifiers and permitted model/usage fields. The experiment submits only the frozen synthetic documents; the checked trace's observation inputs and outputs were absent. |

## Decision

Use LangSmith as the primary held-back evaluation record for the next phase: it already hosts the frozen dataset and its checked model trace exposed token and cost fields. Keep the Langfuse integration available for comparison or targeted tracing. Configuring both tracing credentials enables both integrations, so select one when duplicate application traces are unnecessary. Do not infer that one service is cheaper from this run; no matched total-cost measurement was captured.

Step 4 meets its exit condition: the same held-back dataset was scored in both systems, the results and misses were compared, and the trace, setup, cost, and data-control differences are recorded. The next build phase is the authenticated local API and Langflow review flow.
