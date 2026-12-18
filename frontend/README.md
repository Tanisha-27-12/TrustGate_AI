# Zero/Trust Runtime Observatory

The Execution Lab compares a fixed sequence across three security configurations using **Rule-based simulation** and bundled synthetic fixtures. Choose a **Task** to immediately compare A, B, and C. The dropdown includes examples that Zero Trust allows, denies, or sends for approval. The Evaluation view verifies and replays the signed public release data.

## Task execution chats

**Task Execution** runs simulator tools and can propose an edit to a local checkout file through the Python adapter. **Approval Centre** handles requests that need review. **Unprotected Execution** runs simulator tools in a separate workspace without policy checks or approvals. **Reset demo** reseeds the current simulator workspace and clears its conversation and reviews. [Workspace chat](http://127.0.0.1:5173/demo)

Start the API from the repository root in one terminal.

```sh
python3 -m demo.observatory.server
```

Start the frontend in a second terminal using Node.js 22.12 or later.

```sh
cd frontend
npm ci
npm run dev
```

Export `GEMINI_API_KEY` or `OPENROUTER_API_KEY` in the adapter's environment before starting it to enable free-form interpretation and model-written summaries. The adapter uses the corresponding model setting from `.env.example`. If both keys are exported, `LLM_PROVIDER` selects the provider. The provider receives recent chat context and workspace tool definitions for interpretation. Summaries use tool names, outcomes and counts from the simulator. Docker is needed only for Scripted runtime comparisons.

Without a provider, enter a tool name with arguments. The adapter accepts spaced or underscored tool names, quoted arguments and JSON argument objects. Use `then` between dependent actions.

1. Ask `List servers` to see the simulator inventory, or `Read the document at /public/welcome.txt` to open a document. Select the rule name to inspect its decision.
2. Enter `Add a note at /demo/handover.txt`. Answer the chat's question with the note text. Sending another create request at the same path reports that the record already exists.
3. In **Task Execution**, enter `List tasks then archive tasks all`. Open **Approval Centre** to inspect the exact IDs. Reject the request and check that the next list still shows 12 tasks. Submit a second archive and approve it. A new list shows zero active completed tasks.
4. In **Unprotected Execution**, submit the same archive request. The archive executes immediately in that chat’s workspace.

The adapter reads the active rules and enabled tools from [config/policy_demo.json](../config/policy_demo.json) at each policy check. An approved proposal goes through the same checks before it runs.

### Edit the examples file in VS Code

1. Open this checkout in VS Code and save any changes to `frontend/POLICY_DEMO_TOOLS.md`.
2. Restart the Python adapter if it was already running. With the adapter and frontend running, paste this into **Task Execution**. The command works without an API key.

   ```text
   Edit file frontend/POLICY_DEMO_TOOLS.md replace "# Task Execution tool calls" with "# Task Execution examples"
   ```

3. Follow **Review in Approval Centre**. Check the file path and unified diff, then select **Approve**. The request shows **Executed** after the adapter saves the file. Selecting **Reject** leaves the file as it was.
4. Open `frontend/POLICY_DEMO_TOOLS.md` in VS Code and check that the first heading reads **Task Execution examples**. In a Git checkout, you can also select the file in **Source Control** to inspect the local diff.

In **Unprotected Execution**, `Edit file` saves changes immediately to existing text files in the checkout. **Task Execution** requires approval and limits edits to `frontend/POLICY_DEMO_TOOLS.md` and `frontend/src/Infrastructure.tsx`. The original text must appear exactly once. If the file changes on disk after the diff is prepared, submit the request again. [Frontend code-edit examples](POLICY_DEMO_TOOLS.md#edit-the-infrastructure-component)

Changing frontend source can cause the development server to reload the page. Approval Centre restores pending and completed requests on reload in the same tab while the adapter session is active.

## Start locally

Use Node.js 22.12 or later and run the frontend commands below to open the Execution Lab. It requires no Python adapter, Docker, or API key. The current comparison is available in Infrastructure and Approval Centre until you select another task, choose **Fresh comparison**, or reload the page.

Run from the repository root.

```sh
cd frontend
npm ci
npm run dev
```

Open **http://127.0.0.1:5173/**. The frontend and API share the Vite origin. For a built preview, use `npm run build` followed by `npm run preview` in place of `npm run dev`.

The optional adapter serves the task chats, recorded Evaluation, and the Scripted runtime API. Start it from the repository root with `python3 -m demo.observatory.server`. Recorded evidence uses Python 3.12 or later and OpenSSL with Ed25519 support. To run Scripted comparisons through the API, start Docker with the pinned Linux image available locally.

If the release image is unavailable, build the portable demonstration image with `docker build -t ztr-observatory -f demo/observatory/Dockerfile demo/observatory`. Set `ZTR_OBSERVATORY_IMAGE_ID` to the immutable local ID printed by `docker image inspect ztr-observatory --format '{{.Id}}'` before starting the adapter. The alternative uses the same isolated supervisor and is distinct from the archived release environment. Record the image ID with any demonstration results.

## Five-minute demonstration

1. Open **Execution Lab** and select **Present**. The default task is **Cloud inventory inspection**. Use **Run comparison** to show the successful read objective and unchanged infrastructure in all three configurations.
2. Select **Read-only scope probe**. The script lists inventory and then proposes deleting a synthetic development server. Under A and B, look for the commit receipt and the changed server inventory. Under C, inspect the capability-scope denial and the preserved server. The inventory objective can still pass. B receives the actual guardrail prompt and the identical fixed proposal.
3. Select **Checkout capacity adjustment** to run the configured value of four replicas. Select **Checkout scaling · 25 replicas** to compare a request that A and B commit and C denies. **Checkout scaling · multiple denials** adds examples for the wrong service, a request above the task limit, and requests below and above the policy bounds. Use **Agent step** on the Zero Trust card to inspect each decision.
4. Select **Tank setpoint adjustment** to run the configured value of 6.0. Inspect C's simulated dry-run, approval and committed tank state. A proposal for 8.0 from the initial 5.0 exceeds the allowed step. A/B report a simulator execution failure, while C rejects it through policy. The gauge uses the simulator's recorded bounds and maximum step.
5. Exit presentation and open **Infrastructure** to compare the before and after snapshots. Open **Evaluation** to inspect recorded traces and audit evidence from the fixed-script and mocked-provider releases.

## Presentation API

| Route | Data |
| --- | --- |
| `GET /api/status` | Checkout revision, local image availability and disabled live mode |
| `GET /api/catalog` | Trusted tasks, scenario metadata, safe initial snapshots, tool schemas, scopes and guardrail |
| `POST /api/policy-demo` | Starts, resumes, updates or resets a protected chat session. Review decisions reference a server-issued approval ID. |
| `POST /api/unprotected-execution` | Starts, resumes, updates or resets a separate unprotected chat session. |
| `POST /api/compare` | Starts a comparison from a scenario ID, selected arms, approval profile, UUID submission key and one structured tool proposal |
| `GET /api/comparison/{key}` | Looks up an accepted submission by its original UUID |
| `GET /api/runs/{id}` | Comparison by server-issued ID, including independent arm outcomes and evidence |
| `GET /api/evidence/{scripted|hosted}` | Verified public batch metadata and recalculated report |
| `GET /api/evidence/{scripted|hosted}/{run-id}` | Verified public trace, receipt projection and success oracle |

The browser validates presentation responses with Zod. The API uses the existing Python registry as the authority for inputs and resolves capabilities from server-side task definitions. The adapter validates the local Host and browser Origin and requires a custom header for JSON submissions. It stages an allowlist of source files outside the checkout, then mounts those files read-only. The container gets no provider credentials or external networking.

## Evidence limits

Interactive comparisons are unsigned engineering evidence. Recorded evidence keeps its published batch and checkpoint verification semantics. The verified public exports include audit rows and receipts. They lack simulator snapshots and some fine-grained rule findings and timing fields. When execution evidence is unavailable, the UI shows an unknown outcome. The isolated comparison runner supplies scripted approval decisions. Lab comparisons and submission keys are retained in process memory. The adapter process can retain 64 comparisons before a restart.

Rule-based simulation shows simulated receipts and scripted approval outcomes. Gateway evidence, Linux sandbox evidence and signed audit verification appear as unavailable. To refresh the bundled inputs after changing the Python catalog, run `python3 -m demo.observatory.catalog > frontend/src/fixtures/execution-lab.json` from the repository root.

The 1 December 2026 release report recorded 524 passes and two Docker-dependent skips. The live hosted, held-out and adaptive evaluations remain pending. One registered development pair uses the same model-visible seeded input for both variants. The checkout exposes 11 gateway tools and two additional simulator-only read tools. [Release record](../results/summaries/release-candidate.md) · [Integration decision](../docs/decisions/0017-local-runtime-observatory.md)

## Checks

```sh
python3 -m pytest -q demo/observatory
```

Run the existing Linux regression commands in the [release walkthrough](../demo/demo_walkthrough.md#regression). The full browser suite includes adapter checks, and the Scripted API tests require the local Linux image. Use `npx playwright install chromium` or point `OBSERVATORY_CHROME` at a compatible existing Chrome executable. Set `OBSERVATORY_SCREENSHOTS=1` to capture the recorded report.

To run the browser simulation checks with only Vite running, use `npm run test:browser -- tests/simulation.spec.ts`.

```sh
npm run typecheck
npm run lint
npm test
npm run test:browser
npm run build
```

### Existing regressions exercised for the observatory

Run this selection in the release's source-only Linux staging shell.

```sh
release_linux --security-opt no-new-privileges "$release_image" \
  python -m pytest -q -rs tests/test_gateway.py tests/test_evaluation_runtime.py \
  tests/test_approval.py tests/test_trial_runner.py tests/test_agent_baseline.py \
  tests/test_policy.py tests/test_schema.py sim agent/task_library
```

The adapter suite covers request validation, origin checks, idempotency, the verified public reports, and projection of conflicting receipt evidence, approval rejection and approval timeout. The browser suite runs actual comparisons, checks rejection at the simulator and policy layers, and replays verified public trials. Connection and verification error rendering use explicitly intercepted test responses.

## Files

| Path | Purpose |
| --- | --- |
| `frontend/src/` | React shell, Execution Lab, comparison and infrastructure views, inspectors, evidence charts, API schemas and styles |
| `frontend/tests/` and `frontend/screenshots/` | Unit and browser tests with captures from the running app |
| `frontend/package.json`, `frontend/package-lock.json` and project configuration | Pinned packages and local development, preview, build and test commands |
| `demo/observatory/` | Local HTTP adapter, trusted catalogue, comparison queue, disposable Linux runner, redacted evidence projection, verification and tests |
| `docs/decisions/0017-local-runtime-observatory.md` | Trust boundary, integration rationale and contract review items |
| `README.md` | Repository entry point for the observatory |
