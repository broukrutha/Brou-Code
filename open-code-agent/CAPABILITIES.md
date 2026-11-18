# BrouCode capability guide

Choose **Code chat** for an explanation or a plan. Choose **Repository trial** when you need an actual patch with independent checks. The browser asks before downloading a model. A repository trial runs through the local Python launcher.

| Workflow | What works | Current boundary |
|---|---|---|
| Code chat | Follow-ups, attach a source excerpt, code blocks, local session history, stop waiting | Local endpoint returns a completed message. Browser worker streams. Chat has no filesystem or shell tools. |
| Repository trial | Inspect a Git repository, review each proposed diff, run isolated checks, export a patch from the disposable copy | Requires a local server and an external Python acceptance file. Proposed edits replace unique text in existing files. |
| Terminal | Read-only questions, range reads, search, approved edits, repair, budgets, saved state and resume | Python unittest and plain-JDK checks. JS/TS, HTML, CSS, Go and Rust are available for source inspection and edits. |
| Model choice | Local Ollama-compatible endpoint, explicit remote profile or browser WebLLM | Supported IDs cover Qwen2.5-Coder 1.5B/7B and Qwen3-Coder 30B. Operators control the weights behind an endpoint alias. |
| Skills | Explicit slash command, menu selection or keyword match. One skill per request. | Instructions guide the model. Permissions and verification stay in the controller. |
| Motion | Procedurally shaded 3D sculpture, orbit animation, responsive layout, reduced-motion support | Browser model generation needs WebGPU. CPU inference is available through the local launcher. |

## Which skills ship?

Seven original workflows cover diagnosis, regression tests, patch review, change planning, retry safety interface development and visual review. Two upstream skills ship with their licenses and pinned source links in the Skills screen. Both are plain instructions and require no plugin daemon.

- [Verification before completion · obra/superpowers · MIT](https://github.com/obra/superpowers/tree/22f0b463e7a5e579904dd6211a520321035526f7/skills/verification-before-completion)
- [Frontend design · anthropics/skills · Apache 2.0](https://github.com/anthropics/skills/tree/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/frontend-design)

## Live check on the development host

Qwen2.5-Coder-1.5B-Instruct Q4_K_M, llama.cpp b12499, CPU, six threads, 4096-token context, JSON-schema actions. One trial per held-out task, fixed Git fixture revisions. The benchmark automatically approves changes in disposable fixtures. Weights SHA-256, timings and token counts are in the [raw results](results/skills-live-held.json).

| Task | Independent acceptance | Observed outcome |
|---|---|---|
| Round up to packs of ten | Pass | Completed and verified in 13.90 s |
| Normalize a postal code across files | Fail | Repeated an ineffective action |
| Add an empty-count regression test | Fail | Repository checks passed, but independent acceptance rejected the result |
| Locate inventory logic | Fail | Repeated a read |

Across four attempts, one passed, three failed and none timed out. The runtime reported 10,453 input plus output tokens across all attempts. One success is insufficient for a stable latency estimate. The previous [paired integration benchmark](BENCHMARK.md) measured test-runner efficiency with scripted decisions. Real-model comparison against the baseline and Windows peak memory are pending. The most useful next experiment is to constrain the available actions after a successful read and measure the effect using fresh tasks.

A separate HTTP smoke test used the same native checkpoint to answer a coding question through the launcher's chat route. The browser selector was checked in the hosted UI preview. Browser GPU generation and performance on the target Windows laptop still need measurement.

## Skill selection and navigation evaluation

Try `/visual-review Review the checkout on a phone-sized viewport`. This original BrouCode skill draws on [Taste Skill](https://github.com/Leonxlnx/taste-skill) for visual direction and rendered-page checks. It distinguishes observations from source inspection and offers a manual click path when the agent lacks a browser. [Superpowers](https://github.com/obra/superpowers) provides the verification workflow already included. [Aider's repository map](https://aider.chat/docs/repomap.html) is a reference for future work on larger repositories.

Read-only questions now receive discovery and answer tools. After the same successful read returns the same evidence twice, the provider requests an answer that cites the evidence or explains what is missing. Approvals and edit-task budgets continue to be enforced by the controller.

One live run per task with the same Qwen 1.5B Q4_K_M checkpoint, 4096 context, llama.cpp b12499, six CPU threads and unchanged independent checks increased acceptance from 1/4 to 2/4. The lookup improved and pack-size rounding still passed. Postal-code normalization and the regression-test task failed in both versions. Total tokens across attempts fell from 10,453 to 9,470. These fixtures were previously inspected. The measured gain applies to repository navigation; visual quality and general coding proficiency were not measured. [Before](results/skills-live-held.json) · [After](results/skill-routing-live.json) · [Additional lookup results](results/skill-routing-fresh.json)

Run the additional three lookup fixtures with an editable install and a local model server using `python bench/navigation.py --output fresh.json`. Each fixture includes a file that calls the function and a different file that defines it. The check looks for the expected filename in the answer and verifies that no edits were applied.
