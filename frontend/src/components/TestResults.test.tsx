import { fireEvent, render, screen } from "@testing-library/react";
import { TestResults } from "./TestResults";
import type { TestSelection } from "../api";

const digest = "sha256:" + "a".repeat(64);
const executed: TestSelection[] = [
  { testIdentifier: "p.ATest#fails()", status: "FAIL", reason: "expected 3", selectedBecause: ["p.A#m()"],
    durationMs: 41, exitCode: 1, logExcerpt: "[ERROR] expected 3 but was 4", runnerImageDigest: digest, baseline: "PASS" },
  { testIdentifier: "p.ATest#old()", status: "FAIL", reason: "Failing before this change as well (base run failed).",
    selectedBecause: ["p.A#m()"], durationMs: 5, exitCode: 1, logExcerpt: "x", runnerImageDigest: digest, baseline: "FAIL" },
  { testIdentifier: "p.ATest#passes()", status: "PASS", reason: "", selectedBecause: ["p.A#m()"],
    durationMs: 1250, exitCode: 1, logExcerpt: null, runnerImageDigest: digest, baseline: null },
];

describe("test results", () => {
  it("shows pass/fail badges with duration", () => {
    render(<TestResults executed note="ran" tests={executed} />);
    expect(screen.getAllByText("fail")).toHaveLength(2);
    expect(screen.getByText("pass")).toBeInTheDocument();
    expect(screen.getByText("1.25 s")).toBeInTheDocument();
    expect(screen.getByText("41 ms")).toBeInTheDocument();
  });

  it("marks regression when baseline passed", () => {
    render(<TestResults executed note="ran" tests={executed} />);
    expect(screen.getByText("regression")).toBeInTheDocument();
    expect(screen.getByText("already failing")).toBeInTheDocument();
    expect(screen.getByText(/passed on base/)).toBeInTheDocument();
  });

  it("log excerpt collapsed by default", () => {
    render(<TestResults executed note="ran" tests={executed} />);
    const log = screen.getByText(/expected 3 but was 4/);
    expect(log.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(screen.getAllByText("Build output")[0]);
    expect(log.closest("details")).toHaveAttribute("open");
    expect(screen.getAllByTitle(digest).length).toBeGreaterThan(0);
  });

  it('keeps "not run" wording when all skipped', () => {
    render(
      <TestResults executed={false} note="Selected tests were not run."
        tests={[{ testIdentifier: "p.ATest#t()", status: "SKIPPED", reason: "Not executed: disabled", selectedBecause: [] }]} />,
    );
    expect(screen.getByText("skipped")).toBeInTheDocument();
    expect(screen.getByText("Selected tests were not run.")).toBeInTheDocument();
    expect(screen.queryByText("regression")).not.toBeInTheDocument();
    expect(screen.queryByText("Build output")).not.toBeInTheDocument();
  });

  it("says when no test was discovered", () => {
    render(<TestResults executed={false} note="n" tests={[]} />);
    expect(screen.getByText("No related test was discovered.")).toBeInTheDocument();
  });
});
