#!/usr/bin/env python3
"""Print Markdown tables for a saved run (and its judge file, if present).

Numbers are copied from the run JSON; nothing is recomputed or rounded upstream.
"""

import argparse
from pathlib import Path

from ai_service.config import Settings
from ai_service.evaluation.storage import load_judge, load_run

COLUMNS = (
    ("answer_correctness", "Correct"),
    ("recall_at_k", "Recall@5"),
    ("precision_at_k", "Precision@5"),
    ("mrr", "MRR"),
    ("context_recall", "Ctx recall"),
    ("correct_refusal_rate", "Correct refusal"),
    ("wrong_refusal_rate", "Wrong refusal"),
    ("citation_validity", "Cite valid"),
    ("citation_support", "Cite support"),
)
STAGES = ("retrieval", "context", "generation", "abstention", "error")
BASELINE = "hybrid"


def pct(cell):
    return "null" if cell["mean"] is None else f"{cell['mean'] * 100:.1f}% (n={cell['n']})"


def num(value, digits=0):
    return "null" if value is None else f"{value:,.{digits}f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    directory = Path(Settings().evaluation_runs_directory)
    run = load_run(directory, args.run_id)
    judge = load_judge(directory, args.run_id)
    configs = [c["name"] for c in run["configurations"] if c["name"] in run["aggregates"]]
    agg = run["aggregates"]

    print("### Configuration comparison\n")
    print("| Configuration | " + " | ".join(t for _, t in COLUMNS) + " | Median ms | p95 ms |")
    print("|---" * (len(COLUMNS) + 3) + "|")
    for name in configs:
        a = agg[name]
        cells = [
            num(a[k]["mean"], 3) + f" (n={a[k]['n']})" if k == "mrr" else pct(a[k])
            for k, _ in COLUMNS
        ]
        latency = a["latency_ms"]
        print(
            f"| {name} | " + " | ".join(cells) + f" | {num(latency['median'])} | "
            f"{num(latency['p95'])} |"
        )

    print("\n### Stage latency medians (ms) and provider-reported tokens\n")
    stages = ("optimization_ms", "retrieval_ms", "rerank_ms", "compression_ms", "generation_ms")
    print(
        "| Configuration | " + " | ".join(stages) + " | Answer in/out tokens | "
        "Optimizer in/out tokens | Est. prompt tokens (mean) |"
    )
    print("|---" * (len(stages) + 4) + "|")
    for name in configs:
        a = agg[name]
        t = a["provider_tokens"]
        print(
            f"| {name} | "
            + " | ".join(num(a["stage_latency_ms"][s]["median"], 1) for s in stages)
            + f" | {num(t['answer_input']['total'])} / {num(t['answer_output']['total'])}"
            + f" | {num(t['optimization_input']['total'])} / "
            f"{num(t['optimization_output']['total'])}"
            + f" | {num(a['estimated_prompt_tokens']['mean'])} |"
        )

    print("\n### Correct cases per category\n")
    categories = list(dict.fromkeys(r["category"] for r in run["results"]))
    print("| Category | " + " | ".join(configs) + " |")
    print("|---" * (len(configs) + 1) + "|")
    for category in categories:
        row = []
        for name in configs:
            v = agg[name]["by_category"].get(category)
            row.append(f"{v['correct']}/{v['cases']}" if v else "null")
        print(f"| {category} | " + " | ".join(row) + " |")

    print("\n### Failures by stage\n")
    print("| Configuration | " + " | ".join(STAGES) + " | Total failed |")
    print("|---" * (len(STAGES) + 2) + "|")
    for name in configs:
        f = agg[name]["failures_by_stage"]
        print(f"| {name} | " + " | ".join(str(f[s]) for s in STAGES) + f" | {sum(f.values())} |")

    print(f"\n### Cases worse than the `{BASELINE}` baseline\n")
    index = {(r["config"], r["case_id"]): r for r in run["results"]}
    rows = []
    for r in run["results"]:
        base = index.get((BASELINE, r["case_id"]))
        if r["config"] in (BASELINE, "semantic", "bm25") or base is None:
            continue
        if base["metrics"]["answer_correct"] and not r["metrics"]["answer_correct"]:
            rows.append(
                (
                    r["config"],
                    r["case_id"],
                    r["failure_stage"],
                    r["status"],
                    (r.get("raw_answer") or r.get("error") or "")[:140],
                )
            )
    print("| Configuration | Case | Stage | Status | Answer (truncated) |")
    print("|---|---|---|---|---|")
    for row in rows:
        print("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in row) + " |")
    print(f"\n{len(rows)} case(s).")

    print(f"\n### Cases better than the `{BASELINE}` baseline\n")
    better = [
        (r["config"], r["case_id"], index[(BASELINE, r["case_id"])]["failure_stage"])
        for r in run["results"]
        if r["config"] not in (BASELINE, "semantic", "bm25")
        and (BASELINE, r["case_id"]) in index
        and r["metrics"]["answer_correct"]
        and not index[(BASELINE, r["case_id"])]["metrics"]["answer_correct"]
    ]
    for row in better:
        print(f"- {row[0]} fixed {row[1]} (baseline stage: {row[2]})")
    print(f"\n{len(better)} case(s).")

    if judge:
        print(f"\n### LLM judge estimates ({judge['rubric_version']}, status {judge['status']})\n")
        print(
            "| Configuration | Judged | Faithfulness mean (n, unknown) | "
            "Relevance mean (n, unknown) | Judge median ms | Judge tokens in/out |"
        )
        print("|---|---|---|---|---|---|")
        for name, j in judge["aggregates"].items():
            f, rel = j["faithfulness"], j["answer_relevance"]
            print(
                f"| {name} | {j['judged']} | {num(f['mean'], 3)} ({f['n']}, {f['unknown']}) | "
                f"{num(rel['mean'], 3)} ({rel['n']}, {rel['unknown']}) | "
                f"{num(j['latency_ms']['median'])} | {j['provider_tokens']['input']} / "
                f"{j['provider_tokens']['output']} |"
            )


if __name__ == "__main__":
    main()
