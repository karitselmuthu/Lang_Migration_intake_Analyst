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

2. Copy the returned `run_id` using the keyboard. Read the recommendation, missing information, evidence, rejected alternatives, and review status. The reply ends with the next command to submit. If the status is `waiting_information`, fill in that command's answer or replace `RUN_ID` here and submit:

   ```json
   {"action":"resume","run_id":"RUN_ID","response":{"information":"The Invoice API can be deployed as a container."}}
   ```

   Continue until the run waits for an approval action. With the current prompt, this example usually goes straight to `waiting_approval`; if it does, skip to step 3. The model may return different facts, so follow the actual pending prompt rather than assuming a target.
3. Replace `RUN_ID` and submit this approval command:

   ```json
   {"action":"resume","run_id":"RUN_ID","response":{"action":"approve"}}
   ```

   Confirm the final status is `approved` and the decision is visible. If the run cannot be approved, record the prompt and the step where progress stopped.

## Acceptance checks

| Check | Pass condition | Result / notes |
| --- | --- | --- |
| Keyboard | Start, any clarification, and approval work without a mouse. Focus remains visible and does not become trapped. | **Pass**, 2026-12-26, with a stub analyst. See the second attempt below. |
| 200% zoom | At 200% browser zoom, commands and all review sections remain readable and usable without clipped controls or hidden actions. | **Pass**, 2026-12-26, with emulated 200% zoom and a stub analyst. See the second attempt below. |
| Contrast | Text, controls, status, and keyboard focus are distinguishable and readable in their visible states. Record any failing element and state for correction. | **Pass**, 2026-12-26. See the second attempt below. |
| Unfamiliar reviewer | A person new to the project can follow this page, find the flow, understand the pending prompt, and complete approval without coaching. Record any confusing wording or missing step. | **Pass** (2026-12-26). See the reviewer run below. |

Record the review date, browser and operating system, reviewer, and any issue or screenshot references in the notes column. Mark a check **Pass** only after observing it. If a check fails, fix the issue and repeat that check. Langflow UI acceptance closes when all four checks pass; then update the build-order diagram and README status. The [local API and flow guide](langflow-review.md) has troubleshooting context and the other supported review commands.

The LangChain [tuning results](../README.md#langchain-extraction) and the open [dependency scan findings](../README.md#dependency-scan-2026-12-26) are tracked separately.

## Review attempt: 2026-12-26

Chrome was running on macOS, but Computer Use reported `The browser access host is unavailable`. The built-in browser returned the same error. No Langflow UI was observed, so keyboard, 200% zoom, contrast, and unfamiliar-reviewer results remain pending. The local API and Langflow services were not started for this attempt.

## Second review attempt: 2026-12-26

Reviewer: Claude Code (automated). Browser: Chrome 159 on macOS 27.3, driven through Chrome DevTools with synthetic key events. Langflow 1.14.1 ran on a disposable database with a throwaway login, and the flow was imported through the Langflow API.

**The live model was not exercised.** The documented start command reached the local API, but OpenAI rejected the key in `.env` as expired (HTTP 401), and the chat showed a readable error. The runs below used the real API and workflow with the `FakeAnalyst` from `tests/test_workflow.py` and the document `database engine unknown`.

- **Keyboard:** Sign-in, opening the flow, start, clarification, and approval all worked without a mouse. Playground was the 32nd Tab stop on the canvas, with no trap. Focus returned to the chat input after each response. The run ID is reachable with the Copy message button, which copies the whole message.
- **200% zoom:** Emulated as a 720 × 450 CSS pixel viewport, equivalent to a 1440 × 900 window at 200%. A second full review reached approval with no clipped or off-screen controls. About 215 pixels of chat are visible at once; from the chat input, press Shift+Tab, then use the arrow or Page keys to scroll.
- **Contrast:** Measured Playground text was at least 4.5:1 in the light theme. Lighthouse found no contrast failures on sign-in, the canvas, or Playground in the light theme, or on Playground in the dark theme. Focus rings and the focused input border are black on light backgrounds.

Issues that did not block a check:

- On an empty Langflow instance, the welcome page offers only drag and drop for uploading a flow. The **Upload a flow** button appears once a flow exists.
- Closing Playground with Escape drops focus to the page body instead of the Playground button.
- Lighthouse flagged small touch targets on canvas node handles, which the review does not use.
- Fixed after the review: `waiting_information` and `waiting_approval` replies now end with the next command to submit. A keyboard run at emulated 200% zoom used those commands through to approval, with no focus loss, clipping, or Lighthouse accessibility failures. Re-import `langflow/migration-intake-review.json` to get this change.
- Fixed after the review: text in parentheses or square brackets could render as math in chat replies. Checked in the browser with parentheses, brackets, math delimiters, a Markdown link, an image, and HTML; all displayed as literal text. Bare web addresses still become clickable links that show their real destination.
- With the documented settings, Langflow logs an API key decryption error at startup. Its database in `langflow/.venv` holds a credential saved before `.local_langflow/secret_key` was regenerated. The review flow reads its key from the process environment and does not use that credential.

## Live-model run: 2026-12-26

After the OpenAI key was replaced, the documented Invoice API command ran in the same browser setup at emulated 200% zoom, with the real API and the pinned `gpt-5.4-mini-2026-03-17` model. The model asked for `container_ready`. Answering `yes` in the suggested command produced an AKS recommendation (`application.container_ready`) with a source quote for each extracted fact, and the suggested approval command finished with `Status: approved`. Focus stayed in the chat input and nothing was clipped.

## Unfamiliar-reviewer run: 2026-12-26

A person new to the project completed the review without coaching, as confirmed by the project owner. The API and Langflow were already running and signed in, with the updated flow imported. The saved run `03f9f9d1-4521-49dd-967b-75418840e6bb` used the live model and ended with `Status: approved` for AKS, about three minutes after the first command.

The saved messages show two things to improve:

- An empty message was submitted before approval. It returned `Expecting value: line 1 column 1 (char 0)`, which does not say what to do. The reviewer then sent the approval command successfully. Fixed after the review: empty or non-command messages now say that nothing was sent and which command to submit.
- The clarification used this page's example text, not the command suggested in the reply.

The reviewer's comments and whether they used only the keyboard were not recorded. The keyboard check above was a separate run.

All four checks have passed, so Langflow UI acceptance is closed.
