import { describe, expect, it } from "vitest";
import {
  chartPoints,
  failures,
  ms,
  percent,
  score,
  type Run,
} from "./evaluation";
import { evaluationRun } from "./evaluationFixture";

describe("evaluation formatting", () => {
  it("renders null as n/a, never as zero", () => {
    expect(percent(null)).toBe("n/a");
    expect(percent(0)).toBe("0.0%");
    expect(percent(0.8333)).toBe("83.3%");
    expect(ms(undefined)).toBe("n/a");
    expect(ms(950)).toBe("950.0 ms");
    expect(ms(12345)).toBe("12.35 s");
    expect(score(null)).toBe("n/a");
  });
  it("filters failures by stage and configuration", () => {
    const run = evaluationRun as Run;
    expect(failures(run.results, "all", "all")).toHaveLength(2);
    expect(failures(run.results, "retrieval", "all")[0].case_id).toBe(
      "paraphrase-001",
    );
    expect(failures(run.results, "all", "bm25")).toHaveLength(1);
    expect(failures(run.results, "context", "hybrid")).toHaveLength(0);
  });
  it("builds chart points only for measured configurations", () => {
    expect(chartPoints(evaluationRun as Run)).toEqual([
      { name: "BM25", latency: 6, correctness: 50 },
      { name: "Hybrid (baseline)", latency: 7, correctness: 100 },
    ]);
  });
});
