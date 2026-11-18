# Scripted integration benchmark

Linux x86-64, Bubblewrap, isolated system Python, deterministic-script-v1. The fixture adapter made scripted tool calls. All file operations, approvals in the harness, subprocesses, exit codes, wall times and acceptance checks were real. The model server was unavailable. Live model task success, peak inference memory, token usage, remote cost and Windows timings remain pending.

The exploratory development run passed eight of eight tasks. The discount trace showed the successful focused test immediately followed by full discovery over the same single test file. The experiment changed only target selection. When the sole test file is the requested target, full discovery runs once. Multi-file test suites retain focused then full verification. The new default keeps the broader verification command.

| Paired run metric | Baseline | Optimized |
|---|---:|---:|
| Independent acceptance, 12 tasks × 3 trials | 36/36 (100%) | 36/36 (100%) |
| Held-out acceptance, 4 tasks × 3 trials | 12/12 (100%) | 12/12 (100%) |
| Median time including external verification | 122.75 ms | 80.95 ms |
| Controller test launches | 63 | 33 |
| Controller test time across all attempts | 3.29 s | 1.64 s |
| Model-script tool calls | 150 | 150 |
| Repair proposals / repeated reads | 3 / 3 | 3 / 3 |
| Timeouts | 0 | 0 |

The observed median fell **34.1%**. Per-trial medians were 123.3, 106.3 and 140.6 ms at baseline and 89.5, 64.8 and 93.7 ms after the change. The lookup navigation task was 2% slower by its three-run median and its command sequence was unchanged. Navigation uses no test subprocess. The four held-out tasks were pack-size rounding, postal normalization across files, an empty-count regression test and inventory navigation. None failed.

The tasks are small, scripted, and reused across trials. The 72 attempts represent 12 distinct tasks. Host scheduling affects timings. There is no inference latency in these timings, and the results cannot predict a 34% improvement with Ollama. The best next measurement is the paired real-model run on the laptop, recording invalid tool calls and time spent in inference alongside the test timings. Start with doctor.

[Initial development data](results/initial.json) · [Paired raw rows](results/paired.json) · [Example execution trace](results/discount-trace.json)

For Windows local memory sampling run `& .\bench\measure-local.ps1` from the installed project root. It samples the combined working set of Ollama processes every 500 ms, including server overhead and possible shared pages. Set CODEAGENT_MODEL_REVISION to the digest from your serving runtime. For remote cost estimates set CODEAGENT_INPUT_USD_PER_M and CODEAGENT_OUTPUT_USD_PER_M to your provider's USD prices per million tokens. The harness derives usage from endpoint responses and includes failed attempts when computing tokens per accepted task. A missing usage count yields null.

Subsequent work ran a real Qwen 7B checkpoint on a booking persistence ticket. The live findings, including failed runs, are recorded in [the pilot report](PILOT.md#live-model-findings).
