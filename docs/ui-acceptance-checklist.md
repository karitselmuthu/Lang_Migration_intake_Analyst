# Langflow UI acceptance checklist

Use this with synthetic intake text. The local `.env` already has the required values on the development machine; keep it out of Git. Run both commands from the repository root in separate terminals and leave them running during the review.

## Start the review

Terminal 1 — local API:

```bash
uv run --locked --env-file .env python api_cli.py --state-dir .local_state --port 8765
```

Terminal 2 — Langflow:

```bash
LANGFLOW_AUTO_LOGIN=false LANGFLOW_ENABLE_SIGNUP=false LANGFLOW_ENABLE_SUPERUSER_CLI=false LANGFLOW_CONFIG_DIR=.local_langflow uv run --project langflow --locked --env-file .env langflow run --host 127.0.0.1 --port 7860
```

Open `http://127.0.0.1:7860` and sign in as `architect` using `LANGFLOW_SUPERUSER_PASSWORD` from the local `.env`. Upload `langflow/migration-intake-review.json` if the flow is not already in this Langflow instance. Open its chat panel.

## Complete one review without a mouse

1. From the open flow, use only Tab, Shift+Tab, Enter, and the keyboard to reach the chat input and submit this synthetic command:

   ```json
   {"action":"start","document":"Invoice API. Linux containers are already deployed. No host OS access is required."}
   ```

2. Copy the returned `run_id` using the keyboard. Read the recommendation, missing information, evidence, rejected alternatives, and review status. If `pending.kind` requests information, replace `RUN_ID` and submit:

   ```json
   {"action":"resume","run_id":"RUN_ID","response":{"information":"The Invoice API can be deployed as a container."}}
   ```

   Continue until the run waits for an approval action. The model may return different facts, so follow the actual pending prompt rather than assuming a target.
3. Replace `RUN_ID` and submit this approval command:

   ```json
   {"action":"resume","run_id":"RUN_ID","response":{"action":"approve"}}
   ```

   Confirm the final status is `approved` and the decision is visible. If the run cannot be approved, record the prompt and the step where progress stopped.

## Acceptance checks

| Check | Pass condition | Result / notes |
| --- | --- | --- |
| Keyboard | Start, any clarification, and approval work without a mouse. Focus remains visible and does not become trapped. | Pending |
| 200% zoom | At 200% browser zoom, commands and all review sections remain readable and usable without clipped controls or hidden actions. | Pending |
| Contrast | Text, controls, status, and keyboard focus are distinguishable and readable in their visible states. Record any failing element and state for correction. | Pending |
| Unfamiliar reviewer | A person new to the project can follow this page, find the flow, understand the pending prompt, and complete approval without coaching. Record any confusing wording or missing step. | Pending |

Record the review date, browser and operating system, reviewer, and any issue or screenshot references in the notes column. Mark a check **Pass** only after observing it. If a check fails, fix the issue and repeat that check. Langflow UI acceptance closes when all four checks pass; then update the build-order diagram and README status. The [local API and flow guide](langflow-review.md) has troubleshooting context and the other supported review commands.

The saved LangChain tuning run still needs independent verification, and dependency security checks remain separate project-wide work.
