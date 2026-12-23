"""Side-by-side comparison of two saved runs. Differences are not significance tests."""

METRICS = (
    ("answer_correctness", "correct"),
    ("recall_at_k", "recall@k"),
    ("precision_at_k", "precision@k"),
    ("mrr", "MRR"),
    ("context_recall", "ctx recall"),
    ("correct_refusal_rate", "correct refusal"),
    ("wrong_refusal_rate", "wrong refusal"),
    ("citation_validity", "cite valid"),
    ("citation_support", "cite support"),
)


def outcome(result: dict) -> str:
    return result.get("failure_stage") or "correct"


def compare_runs(a: dict, b: dict) -> dict:
    warnings = []
    for key in ("sha256",):
        if (a.get("dataset") or {}).get(key) != (b.get("dataset") or {}).get(key):
            warnings.append("Dataset hashes differ; results are not directly comparable.")
    if (a.get("corpus") or {}).get("sha256") != (b.get("corpus") or {}).get("sha256"):
        warnings.append("Corpus hashes differ; results are not directly comparable.")
    configs = [c for c in a.get("aggregates", {}) if c in b.get("aggregates", {})]
    rows = []
    for config in configs:
        left, right = a["aggregates"][config], b["aggregates"][config]
        row = {"config": config}
        for key, _ in METRICS:
            x, y = left[key]["mean"], right[key]["mean"]
            row[key] = {
                "a": x,
                "b": y,
                "delta": None if x is None or y is None else y - x,
                "n_a": left[key]["n"],
                "n_b": right[key]["n"],
            }
        row["median_ms"] = {"a": left["latency_ms"]["median"], "b": right["latency_ms"]["median"]}
        row["p95_ms"] = {"a": left["latency_ms"]["p95"], "b": right["latency_ms"]["p95"]}
        rows.append(row)
    index_a = {(r["config"], r["case_id"]): r for r in a.get("results", [])}
    changed = []
    for r in b.get("results", []):
        before = index_a.get((r["config"], r["case_id"]))
        if before is not None and outcome(before) != outcome(r):
            changed.append(
                {
                    "config": r["config"],
                    "case_id": r["case_id"],
                    "a": outcome(before),
                    "b": outcome(r),
                }
            )
    return {
        "run_a": a.get("run_id"),
        "run_b": b.get("run_id"),
        "warnings": warnings,
        "rows": rows,
        "changed": changed,
    }


def _fmt(value, digits=3):
    return "null" if value is None else f"{value:.{digits}f}"


def format_comparison(report: dict) -> str:
    lines = [f"A = {report['run_a']}   B = {report['run_b']}"]
    lines += [f"WARNING: {w}" for w in report["warnings"]]
    for row in report["rows"]:
        lines.append(f"\n[{row['config']}]")
        for key, label in METRICS:
            cell = row[key]
            lines.append(
                f"  {label:16} A {_fmt(cell['a'])} (n={cell['n_a']})  "
                f"B {_fmt(cell['b'])} (n={cell['n_b']})  Δ {_fmt(cell['delta'])}"
            )
        lines.append(
            f"  {'median / p95 ms':16} A {_fmt(row['median_ms']['a'], 1)} / "
            f"{_fmt(row['p95_ms']['a'], 1)}  B {_fmt(row['median_ms']['b'], 1)} / "
            f"{_fmt(row['p95_ms']['b'], 1)}"
        )
    lines.append(f"\nChanged outcomes ({len(report['changed'])}):")
    lines += [
        f"  {c['config']:20} {c['case_id']:16} {c['a']} -> {c['b']}" for c in report["changed"]
    ]
    return "\n".join(lines)
