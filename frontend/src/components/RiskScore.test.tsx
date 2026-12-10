import { render } from "@testing-library/react";
import { RISK_THRESHOLDS, RiskScore, RunStatusText } from "./common";

describe("RiskScore", () => {
  it("draws the score on a 0-100 gauge with ADR 0004 threshold ticks", () => {
    const { container } = render(<RiskScore score={45} level="MEDIUM" />);
    const width = Number(container.querySelector("svg")!.getAttribute("width"));
    const fill = container.querySelector(".gauge-fill")!;
    expect(Number(fill.getAttribute("width"))).toBeCloseTo(width * 0.45);
    const ticks = [...container.querySelectorAll(".gauge-tick")].map((t) => Number(t.getAttribute("x1")));
    expect(ticks).toEqual(RISK_THRESHOLDS.map((t) => (t / 100) * width));
    expect(container.textContent).toBe("45medium");
  });

  it("shows a dash, not zero, when a run was not scored", () => {
    const { container } = render(<RiskScore score={null} level={null} />);
    expect(container.textContent).toBe("—");
    expect(container.querySelector("svg")).toBeNull();
  });

  it("marks only high/critical as levels needing attention", () => {
    const { container } = render(<RiskScore score={82} level="CRITICAL" size="lg" />);
    expect(container.firstElementChild!.className).toContain("level-critical");
    expect(container.textContent).toContain("/100");
  });
});

describe("RunStatusText", () => {
  it("renders plain lowercase text and an animated hint only while pending", () => {
    const done = render(<RunStatusText status="COMPLETED" />);
    expect(done.container.textContent).toBe("completed");
    expect(done.container.querySelector(".status-dots")).toBeNull();
    const pending = render(<RunStatusText status="RUNNING" />);
    expect(pending.container.querySelector(".status-dots")).not.toBeNull();
  });
});
