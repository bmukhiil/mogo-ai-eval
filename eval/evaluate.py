from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.agent import run_dataset
from src.models import Decision, EvaluationSummary


STRAIGHTFORWARD_CASE_IDS = {
    "CASE-001",
    "CASE-003",
    "CASE-004",
    "CASE-005",
    "CASE-006",
    "CASE-007",
    "CASE-008",
    "CASE-009",
}
AMBIGUOUS_CASE_IDS = {"CASE-010", "CASE-011", "CASE-012", "CASE-013"}
MESSY_CASE_IDS = {"CASE-002", "CASE-014", "CASE-015"}


def _percent(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round((numerator / denominator) * 100, 2)


def summarize(summary: EvaluationSummary) -> dict[str, object]:
    outputs = summary.outputs
    accuracy_hits = sum(
        1 for item in outputs if item.expected_decision is not None and item.output.decision == item.expected_decision
    )
    decision_counts = {
        "APPROVE": sum(1 for item in outputs if item.output.decision == Decision.APPROVE),
        "DENY": sum(1 for item in outputs if item.output.decision == Decision.DENY),
        "ESCALATE": sum(1 for item in outputs if item.output.decision == Decision.ESCALATE),
    }
    ambiguous_escalated = sum(
        1 for item in outputs if item.case_id in AMBIGUOUS_CASE_IDS and item.output.decision == Decision.ESCALATE
    )
    straightforward_not_escalated = sum(
        1 for item in outputs if item.case_id in STRAIGHTFORWARD_CASE_IDS and item.output.decision != Decision.ESCALATE
    )
    messy_escalated = sum(
        1 for item in outputs if item.case_id in MESSY_CASE_IDS and item.output.decision == Decision.ESCALATE
    )
    return {
        "accuracy": round(accuracy_hits / summary.total_cases, 4),
        "decision_counts": decision_counts,
        "ambiguous_cases_escalated_pct": _percent(ambiguous_escalated, len(AMBIGUOUS_CASE_IDS)),
        "straightforward_cases_not_escalated_pct": _percent(
            straightforward_not_escalated, len(STRAIGHTFORWARD_CASE_IDS)
        ),
        "messy_cases_escalated_pct": _percent(messy_escalated, len(MESSY_CASE_IDS)),
        "model_success_count": summary.metadata.get("model_success_count", 0),
        "model_retry_count": summary.metadata.get("model_retry_count", 0),
        "fallback_count": summary.metadata.get("fallback_count", 0),
        "normalized_success_count": summary.metadata.get("normalized_success_count", 0),
        "normalized_retry_success_count": summary.metadata.get("normalized_retry_success_count", 0),
        "hard_failure_count": summary.metadata.get("hard_failure_count", 0),
        "case_results": [item.model_dump(mode="json") for item in outputs],
    }


def run_full_evaluation(
    cases_path: str = "cases.json",
    api_key: str | None = None,
    model: str | None = None,
    trace_enabled: bool = False,
) -> dict[str, object]:
    return summarize(run_dataset(cases_path=cases_path, api_key=api_key, model=model, trace_enabled=trace_enabled))


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the transaction review agent.")
    parser.add_argument("--cases", default="cases.json", help="Path to cases.json")
    parser.add_argument("--api-key", help="OpenRouter API key override.")
    parser.add_argument("--model", help="OpenRouter model override.")
    parser.add_argument("--trace", action="store_true", help="Print progress tracing to stderr.")
    args = parser.parse_args()

    result = run_full_evaluation(
        cases_path=args.cases,
        api_key=args.api_key,
        model=args.model,
        trace_enabled=args.trace,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
