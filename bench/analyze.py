"""Turn benchmark JSONL into markdown tables: per-task results, per-split summary, where time went.

    python bench/analyze.py bench/results/results-*.jsonl
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict


def load(paths):
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            rows += [json.loads(l) for l in fh if l.strip()]
    return rows


def med(xs):
    xs = list(xs)
    return statistics.median(xs) if xs else float("nan")


def summary(rows):
    out = ["| variant | split | runs | accepted | pass % | verified-but-rejected | median wall, accepted (s) | budget stops | tokens per accepted task | model calls / run | invalid actions | patch errors | repeated reads | test time (s) |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    variants = sorted({r["variant"] for r in rows}, key=lambda v: (v != "baseline", v))
    for split in ("tune", "heldout", "all"):
        for v in variants:
            rs = [r for r in rows if r["variant"] == v and (split == "all" or r["split"] == split)]
            if not rs:
                continue
            acc = [r for r in rs if r["accepted"]]
            tok = sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs)
            false_ok = sum(1 for r in rs if r["status"] == "verified" and not r["accepted"])
            out.append(f"| {v} | {split} | {len(rs)} | {len(acc)} | {100 * len(acc) / len(rs):.0f}% | {false_ok} | "
                       f"{med(r['wall_s'] for r in acc):.0f} | {sum(r['status'] == 'budget_exhausted' for r in rs)} | "
                       f"{(tok / len(acc)) if acc else float('inf'):,.0f} | {statistics.mean(r['model_calls'] for r in rs):.1f} | "
                       f"{sum(r['format_errors'] for r in rs)} | {sum(r['patch_errors'] for r in rs)} | "
                       f"{sum(r['repeated_reads'] for r in rs)} | {sum(r['test_time_s'] for r in rs):.1f} |")
    return "\n".join(out)


def per_task(rows):
    variants = sorted({r["variant"] for r in rows}, key=lambda v: (v != "baseline", v))
    by = defaultdict(list)
    for r in rows:
        by[(r["task"], r["variant"])].append(r)
    tasks = sorted({(r["split"], r["task"], r["category"]) for r in rows})
    head = "| split | task | category | " + " | ".join(f"{v}: result (wall s, calls, tokens)" for v in variants) + " |"
    out = [head, "|" + "---|" * (3 + len(variants))]
    for split, task, cat in tasks:
        cells = []
        for v in variants:
            rs = by.get((task, v), [])
            cells.append("; ".join(f"{'PASS' if r['accepted'] else 'fail'}/{r['status']} ({r['wall_s']:.0f}, {r['model_calls']}, "
                                   f"{r['prompt_tokens'] + r['completion_tokens']})" for r in rs) or "-")
        out.append(f"| {split} | {task} | {cat} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def time_breakdown(rows):
    out = ["| variant | total wall (s) | model (s) | tests (s) | controller+harness (s) | input tokens | output tokens | output tok share of model time* |",
           "|---|---|---|---|---|---|---|---|"]
    for v in sorted({r["variant"] for r in rows}, key=lambda v: (v != "baseline", v)):
        rs = [r for r in rows if r["variant"] == v]
        wall = sum(r["wall_s"] for r in rs)
        model = sum(r["model_time_s"] for r in rs)
        tests = sum(r["test_time_s"] for r in rs)
        pin = sum(r["prompt_tokens"] for r in rs)
        pout = sum(r["completion_tokens"] for r in rs)
        out.append(f"| {v} | {wall:.0f} | {model:.0f} ({100 * model / wall:.0f}%) | {tests:.1f} | {wall - model - tests:.0f} | "
                   f"{pin:,} | {pout:,} | {100 * (pout / 5.9) / model if model else 0:.0f}% |")
    out.append("\n*estimated from the measured decode rate (~5.9 tok/s) on this host; the rest is prompt evaluation.")
    return "\n".join(out)


def stops(rows):
    out = ["| variant | stop reasons (count) |", "|---|---|"]
    for v in sorted({r["variant"] for r in rows}, key=lambda v: (v != "baseline", v)):
        c = Counter((r["status"] + (": " + r["stop_reason"][:60] if r["status"] not in ("verified",) else ""))
                    for r in rows if r["variant"] == v)
        out.append(f"| {v} | " + "<br>".join(f"{k} ({n})" for k, n in c.most_common()) + " |")
    return "\n".join(out)


if __name__ == "__main__":
    rows = load(sys.argv[1:])
    print("## Summary\n\n" + summary(rows) + "\n\n## Per task\n\n" + per_task(rows)
          + "\n\n## Where the time went\n\n" + time_breakdown(rows) + "\n\n## Why runs stopped\n\n" + stops(rows))
