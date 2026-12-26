"""Run with medenv's python -m evaluations.evaluate. Only pytest owns database setup."""

import json
import math
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from statistics import median

import pytest

HERE = Path(__file__).resolve().parent


def summarize(records):
    times = sorted(turn["ms"] for row in records for turn in row["turns"])
    labels = [row for row in records if row.get("expected_intent")]
    tools = [tool for row in records for tool in row["tools"]]
    completed = sum(row["passed"] for row in records)
    correct = sum(row.get("intent") == row["expected_intent"] for row in labels)
    return {
        "mode": "Synthetic DRF and LangGraph replay with scripted NLU and vector scores",
        "scenarios": len(records), "completed": completed,
        "task_completion": completed / len(records) if records else None,
        "intent_correct": correct, "intent_labeled": len(labels),
        "intent_accuracy": correct / len(labels) if labels else None,
        "turns": len(times), "tool_calls": len(tools),
        "tool_errors": dict(Counter(t["error"] for t in tools if t["error"])),
        "latency_ms": {
            "median": round(median(times), 2) if times else None,
            "p95": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        },
        "token_usage": None,  # No language provider ran and no token counts were returned.
    }


class Recorder:
    def __init__(self):
        self.cases = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
        self.results = {}

    def pytest_runtest_logreport(self, report):
        for key, value in report.user_properties:
            if key == "scenario" and report.when == "call":
                self.results[value["id"]] = dict(value, passed=report.passed)

    def records(self):
        # Include missing cases in the denominator even if pytest failed in fixture setup.
        return [self.results.get(c["id"], {
            "id": c["id"], "category": c["category"], "expected_intent": c["expect"].get("intent"),
            "turns": [], "tools": [], "passed": False,
        }) for c in self.cases]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    parser.add_argument("--demo", type=Path, help="Save the successful demo conversation as an HTML replay")
    args = parser.parse_args()
    recorder = Recorder()
    code = pytest.main([str(HERE / "test_scenarios.py"), "-q", "--tb=short"], plugins=[recorder])
    if not recorder.results:
        return code or 1
    records = recorder.records()
    summary = summarize(records)
    print(json.dumps(summary, indent=2))
    report = {"summary": summary, "cases": [
        {**row, "turns": [{k: t[k] for k in ("step", "status", "ms")} for t in row["turns"]]}
        for row in records
    ]}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if code or summary["completed"] != len(records):
        return code or 1
    if args.demo:
        turns = recorder.results["demo"]["turns"]
        template = (HERE / "replay.html.in").read_text(encoding="utf-8")
        data = json.dumps(turns).replace("<", "\\u003c")
        args.demo.write_text(template.replace("__TURNS__", data), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
