# Local API and Langflow review

Step 5a wraps the existing durable LangGraph workflow in a localhost JSON API. Step 5b supplies an importable Langflow 1.14.1 flow with Chat Input → Migration Intake Review → Chat Output. The Langflow component calls the same API for `start`, `status`, and `resume`; it does not choose a placement target or create Azure resources.

## Start the API

Set `INTAKE_API_KEY` to a random secret of at least 24 characters in the ignored `.env` file. The same value must be available to the Langflow process. `OPENAI_API_KEY` is needed when starting or clarifying a run; status and approval do not call the model. From the repository root:

```bash
uv run --locked --env-file .env python api_cli.py --state-dir .local_state --port 8765
```

The API binds only to `127.0.0.1`. It accepts JSON text, not file paths or file uploads. File-name traversal is therefore outside its input contract; unknown `file` and upload fields and traversal-shaped URL routes are rejected. Requests require `Authorization: Bearer <INTAKE_API_KEY>`. Its routes are:

| Method | Route | Body |
| --- | --- | --- |
| POST | `/runs` | `{"document":"intake text"}` |
| GET | `/runs/{run_id}` | None |
| POST | `/runs/{run_id}/resume` | `{"response":{"action":"approve"}}` or a valid clarification/override response |

The API rejects missing or wrong keys, invalid JSON, wrong content types, oversized documents, and unknown routes. It returns JSON with `Cache-Control: no-store` and does not log request paths or document bodies. The SQLite checkpoint and signing files remain under `.local_state` with the workflow's private permissions and integrity check.

## Start Langflow and import the review flow

Langflow dependencies are isolated in `langflow/pyproject.toml` and `langflow/uv.lock`; they do not change the analyst's core environment. Set `LANGFLOW_SUPERUSER=architect` and a strong `LANGFLOW_SUPERUSER_PASSWORD` in the ignored `.env`. Langflow requires the password at server startup when automatic login is disabled, including after a user has been created with `langflow superuser`. Install and start a sign-in-required local instance:

```bash
uv sync --project langflow --locked
LANGFLOW_AUTO_LOGIN=false LANGFLOW_ENABLE_SIGNUP=false LANGFLOW_ENABLE_SUPERUSER_CLI=false LANGFLOW_CONFIG_DIR=.local_langflow uv run --project langflow --locked --env-file .env langflow run --host 127.0.0.1 --port 7860
```

No password or intake API key is stored in the exported flow. Open `http://127.0.0.1:7860`, sign in as `architect` with the password from your local `.env`, and import `langflow/migration-intake-review.json` via **Upload a flow**. The flow's Chat Input accepts one JSON command at a time. [Langflow's authentication guide](https://docs.langflow.org/configuration-authentication/) explains the required password setting.

```json
{"action":"start","document":"Invoice API. Linux containers are already deployed. No host OS access is required."}
{"action":"status","run_id":"RUN_ID"}
{"action":"resume","run_id":"RUN_ID","response":{"action":"approve"}}
{"action":"resume","run_id":"RUN_ID","response":{"action":"override","target":"VM","reason":"Vendor support"}}
{"action":"resume","run_id":"RUN_ID","response":{"information":"Engine: PostgreSQL"}}
```

Copy the `run_id` returned by `start`. `pending.kind` identifies whether to submit information or an approval action. The component calls only `http://127.0.0.1:8765`, reads the API key from the Langflow process environment, and escapes markup in chat output. A disabled API returns an explicit error. Do not enter real client intake text into this learning flow.

## Verification and limits

The export was generated from Langflow 1.14.1's node template builder, passed `lfx validate`, and completed a disposable `lfx run` sequence through the local API: start → status → approve. API tests cover missing/wrong keys, malformed/wrong-type/oversized inputs, path rejection, clarification, approval, override, and restart recovery. A local Playwright browser check verified sign-in, importing the exported flow, and a live synthetic start → clarification → approval run. The review output shows recommendation, missing information, evidence, rejected alternatives, and status in that order. A formatting test checks that source HTML and Markdown stay inert. Keyboard-only approval, 200% zoom, contrast, and an unfamiliar reviewer's usability pass still need verification before claiming full UI acceptance. Use the [UI acceptance checklist](ui-acceptance-checklist.md) to run and record those checks.

```bash
uv run --locked python -m unittest discover -s tests -v
uv run --locked python langflow/smoke_test.py
uv run --project langflow --locked lfx validate langflow/migration-intake-review.json
uv run --project langflow --locked python langflow/test_review_component.py
```
