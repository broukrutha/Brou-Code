# Pilot for teams running appointment-booking services

**Buyer hypothesis.** A technical founder or engineering lead maintaining a booking integration may pay to reduce the human time required to review recurring reliability fixes. A concrete first job is to make retried provider events safe while preserving booking IDs, reference codes and cancellation state. A reviewer supplies the business contract once and can apply it to competing patches. Customer demand, willingness to pay and repeat usage have not yet been established.

## What a design partner can try

1. Pick an actual maintenance ticket and specify the observable outcomes before running a model. Choose a small dependency-light Python service for this pilot.
2. Keep independent Python unittest checks outside the target repository. On a working branch, run `codeagent trial "your maintenance ticket" --profile local --acceptance C:\checks\booking_contract.py --output C:\checks\candidate.patch`.
3. Trial copies the supported working files, including current edits. Its baseline acceptance run can supply the model with the actual project function at the failing stack frame. It keeps operator test code outside the model transcript. Review the diff. The assistant runs the repository tests and then the operator suite in an isolated copy. Every mandatory check must finish within the test budget. A green repository run alone cannot complete a gated change.
4. A successful trial rechecks the source tree and uses `git apply --check` before exporting. The original checkout is untouched. A failed trial exports no candidate. Trial scratch work is disposable and cannot be resumed once discarded. Export `codeagent receipt FULL_SESSION_PATH` to get the base revision, approval count, final file hashes, model usage when reported, and the exit code for each check. The summary omits prompts, source and test logs. It is a local record without a signature. A reviewer can rerun the pinned suite before merging.

The independent checks are available inside the test container during execution. Keep credentials and production records out of tests. The evidence covers the chosen contract and module. A test outcome alone cannot establish that a service is correct for every input.

## Reproduce the reference pilot

We used the booking persistence module from the author's Ai-Calling-Agent repository at a pinned revision. The harness verifies its normalized SHA-256 and copies that file into a disposable repository. It replaces clock, configuration and logging dependencies with minimal fixtures. The SQLite schema, migrations, connection management, booking save and cancellation functions execute from the real module. Each test creates a fresh database. No production booking or provider is contacted.

The shortest Windows replay is `./pilot.ps1` from the open-code-agent directory. It uses your existing Python 3.11+, Git and running Podman machine, fetches the pinned source, and writes booking-review.json. Add `-ProfileName local` to use your running model server, or `-Checkout PATH` to use an existing checkout. This launcher still needs an on-device Windows test.

For manual setup from the installed project directory in PowerShell:

```powershell
git clone https://github.com/broukrutha/Ai-Calling-Agent.git ..\calling-pilot
git -C ..\calling-pilot checkout --detach 8cd882b8ec89b20ade0267f1064c07ae97d03393
& .\.venv\Scripts\python.exe pilot/run_booking.py ..\calling-pilot --profile fixture --output results/my-replay.json
$env:CODEAGENT_TOOL_FORMAT = 'json'
& .\.venv\Scripts\python.exe pilot/run_booking.py ..\calling-pilot --profile local --output results/my-model.json
```

This harness automatically approves edits only in its temporary checkout. The application CLI prompts the developer before writing. The booking-source checkout is read-only to the harness. [Pinned source](https://github.com/broukrutha/Ai-Calling-Agent/blob/8cd882b8ec89b20ade0267f1064c07ae97d03393/voice_agent/booking/store.py)

## What failed in the actual module

The original store inserted a row on each delivery. A repeat UID collided with its unique SQLite constraint. Our seven independent tests cover sequential delivery, six simultaneous workers, retries with a changed payload, cancellation followed by redelivery, retry after reopening the database, distinct bookings, and rollback after an unrelated integrity failure.

In ten deterministic trials, the unmodified store failed five checks. An intentionally incomplete patch passed the smoke suite but returned the wrong booking reference on a replay. The operator suite rejected it each time. The final patch acquired SQLite's write transaction before reading or inserting and returned the existing record on a duplicate. It passed all seven checks in every trial. Serializing writers can increase contention. The six-worker test establishes behavior for that case only. End-to-end calls, provider delivery, multi-host databases and sustained-load latency were outside this experiment.

[Replay evidence](results/booking-pilot.json) · [Repeated trials](results/booking-repeat.json)

## Commercial experiment

Recruit three teams that already maintain a booking or webhook integration. Have each team supply five recent retry, state-transition or persistence tickets and define independent checks. Hold those checks fixed. Alternate comparable tasks between their usual workflow and the assistant. Collect active reviewer minutes, accepted changes on first review, inference time/cost per accepted change, and whether they bring a second ticket without prompting. Include rejected and abandoned runs.

Suggested decision rule for this pilot: at least two teams return with another ticket, at least one agrees to pay for the next batch, and median active review time falls by 25% without an increase in accepted regressions. These are proposed targets. Pilot results above measure engineering behavior only. Pricing, revenue and company valuation remain open questions.

## Live model findings

We loaded the **official Qwen2.5-Coder-7B-Instruct Q4_K_M GGUF** on a local Linux CPU with llama.cpp build 12499 (401563f10), temperature 0. We verified the 4,683,073,536-byte download against its published SHA-256, `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`. These were actual inference requests with tool calls, repository reads and disposable writes. Windows, Ollama and remote GPU serving remain untested for this pilot. [Weights](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF)

| Attempt on the same ticket | Observed result | Evidence |
|---|---|---|
| Native tool calling, 4K context | The first response spent 1,000 completion tokens without a valid action. The server process terminated during the next request. This run has no quality verdict. | [Interrupted run](results/booking-live.json) |
| Schema-constrained actions, 8K context | Three identical literal searches for “provider booking UID” returned zero results. The controller stopped. | [Search baseline](results/booking-live-json.json) |
| Identifier-aware retrieval, 8K context | The model found and read the real store. It edited a lookup function and introduced an indentation error. The smoke test caught it. Repeated stale proposals stopped the run. This experiment preceded syntax preflight. | [Retrieval run](results/booking-live-retrieval.json) |
| Disposable trial seeded by the failing function, 8K context | The model edited the correct function but substituted the provider ID for the local database ID. A smoke assertion caught the mismatch. Four model calls used 6,023 reported tokens in 43.3 seconds including the trial workflow. No patch was exported. | [Live trial](results/booking-live-trial.json) |

**Decision:** proceed with supervised design-partner evaluation. All three completed model runs failed to produce an accepted fix. The fourth attempt was interrupted. Ten scripted passes establish repeatability of the verifier and of a known candidate. They do not establish autonomous solve rate. A single ticket with iterative tuning has no predictive reliability for other teams. The most informative next model evaluation is a head-to-head on fresh tickets, with fixed operator suites, measuring accepted patches and reviewer minutes. The historical scripted speedup in BENCHMARK.md excludes inference and cannot be applied to these runs.
