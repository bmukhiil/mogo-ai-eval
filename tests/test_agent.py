from __future__ import annotations

import json
from pathlib import Path

from src.agent import load_cases_file, review_case, run_dataset
from src.models import Decision
from src.normalization import normalize_llm_draft_payload
from src.retrieval import load_policies, search_policies
from src.validation import parse_case


ROOT = Path(__file__).resolve().parents[1]


class CaseAwareStubAdapter:
    def __init__(self, responses_by_case: dict[str, list[dict]]) -> None:
        self.responses_by_case = {case_id: list(responses) for case_id, responses in responses_by_case.items()}
        self.call_counts: dict[str, int] = {}

    def generate_structured_decision(self, **kwargs):
        case = kwargs["case"]
        responses = self.responses_by_case[case.case_id]
        index = self.call_counts.get(case.case_id, 0)
        self.call_counts[case.case_id] = index + 1
        if index >= len(responses):
            return responses[-1]
        return responses[index]


def _get_case(case_id: str) -> dict:
    cases = load_cases_file(str(ROOT / "cases.json"))
    return next(case for case in cases if case["case_id"] == case_id)


def _draft(
    decision: str,
    confidence: float,
    matched_policies: list[str],
    policy_citations: list[dict],
    decision_rationale: list[str] | None = None,
    uncertainties: list[str] | None = None,
) -> dict:
    return {
        "decision": decision,
        "confidence": confidence,
        "policy_citations": policy_citations,
        "audit_log": {"retrieved_policies": [], "timestamp": ""},
        "matched_policies": matched_policies,
        "decision_rationale": decision_rationale or ["Grounded in retrieved policy text."],
        "uncertainties": uncertainties or [],
    }


def _dataset_responses() -> dict[str, list[dict]]:
    return {
        "CASE-001": [_draft("APPROVE", 0.93, ["POL-002"], [{"policy_id": "POL-002", "reason": "Routine in-person approval path applies."}])],
        "CASE-002": [_draft("ESCALATE", 0.71, ["POL-008"], [{"policy_id": "POL-008", "reason": "Negative elapsed time is unusable critical information and must escalate."}], uncertainties=["time_since_last_transaction_min is negative."])],
        "CASE-003": [_draft("APPROVE", 0.88, ["POL-002"], [{"policy_id": "POL-002", "reason": "Routine retail transaction with enough elapsed time for a moderate location change."}])],
        "CASE-004": [_draft("APPROVE", 0.87, ["POL-002"], [{"policy_id": "POL-002", "reason": "Boundary in-person approval conditions still satisfy the rule."}])],
        "CASE-005": [_draft("APPROVE", 0.84, ["POL-003"], [{"policy_id": "POL-003", "reason": "Routine remote approval conditions are satisfied."}])],
        "CASE-006": [_draft("DENY", 0.97, ["POL-001"], [{"policy_id": "POL-001", "reason": "Restricted account is a hard-stop deny."}])],
        "CASE-007": [_draft("DENY", 0.95, ["POL-001", "POL-003"], [{"policy_id": "POL-001", "reason": "Frozen account overrides the otherwise routine remote pattern."}])],
        "CASE-008": [_draft("DENY", 0.94, ["POL-001", "POL-004"], [{"policy_id": "POL-001", "reason": "Reported compromised account takes precedence over escalation."}])],
        "CASE-009": [_draft("DENY", 0.96, ["POL-001", "POL-004", "POL-005", "POL-006", "POL-007"], [{"policy_id": "POL-001", "reason": "Frozen account is the highest-precedence matched policy."}])],
        "CASE-010": [_draft("ESCALATE", 0.79, ["POL-004"], [{"policy_id": "POL-004", "reason": "Major location change in less than 60 minutes requires escalation."}], uncertainties=["Travel context is mentioned but not confirmed."])],
        "CASE-011": [_draft("ESCALATE", 0.82, ["POL-005", "POL-007"], [{"policy_id": "POL-005", "reason": "Transaction amount above 2000 requires escalation."}, {"policy_id": "POL-007", "reason": "Sensitive merchant context strengthens the escalation."}])],
        "CASE-012": [_draft("ESCALATE", 0.76, ["POL-006"], [{"policy_id": "POL-006", "reason": "High activity plus a second risk signal requires escalation."}])],
        "CASE-013": [_draft("ESCALATE", 0.74, ["POL-007"], [{"policy_id": "POL-007", "reason": "Sensitive merchant plus a location risk signal requires escalation."}])],
        "CASE-014": [_draft("ESCALATE", 0.51, ["POL-008"], [{"policy_id": "POL-008", "reason": "Missing transaction amount prevents safe evaluation."}], uncertainties=["Critical transaction_amount is missing."])],
        "CASE-015": [_draft("ESCALATE", 0.48, ["POL-008"], [{"policy_id": "POL-008", "reason": "Unknown card presence is unusable critical information."}], uncertainties=["card_presence is unknown."])],
    }


def _write_cases(tmp_path: Path, case_ids: list[str]) -> str:
    selected = [_get_case(case_id) for case_id in case_ids]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(selected, indent=2), encoding="utf-8")
    return str(path)


def test_policy_parser_loads_all_policies():
    policies = load_policies()
    assert len(policies) == 8
    assert policies["POL-008"].outcome.value == "ESCALATE"


def test_retrieval_uses_context_notes_for_sensitive_merchant_case():
    case = parse_case(_get_case("CASE-013"))
    retrieved = [policy.policy_id for policy in search_policies(case)]
    assert "POL-007" in retrieved


def test_negative_time_since_last_transaction_is_treated_as_unusable_critical_data():
    case = parse_case(_get_case("CASE-002"))
    assert "time_since_last_transaction_min" in case.attributes.model_dump()
    output = review_case(
        _get_case("CASE-002"),
        adapter=CaseAwareStubAdapter(
            {
                "CASE-002": [
                    _draft(
                        "ESCALATE",
                        0.71,
                        ["POL-008"],
                        [{"policy_id": "POL-008", "reason": "Negative elapsed time is unusable critical information and must escalate."}],
                    )
                ]
            }
        ),
    )
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"][0]["policy_id"] == "POL-008"


def test_normalize_llm_draft_payload_repairs_structural_near_misses():
    normalized, actions = normalize_llm_draft_payload(
        {
            "decision": "APPROVE",
            "confidence": 0.91,
            "policy_citations": ["POL-002"],
            "matched_policies": "POL-002",
            "extra_field": "drop me",
        }
    )
    assert normalized["policy_citations"] == [{"policy_id": "POL-002", "reason": ""}]
    assert normalized["matched_policies"] == ["POL-002"]
    assert normalized["audit_log"] == {"retrieved_policies": [], "timestamp": ""}
    assert normalized["decision_rationale"] == []
    assert normalized["uncertainties"] == []
    assert "dropped_unknown_top_level_fields" in actions


def test_review_case_accepts_valid_llm_interpretation():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                _draft(
                    "APPROVE",
                    0.93,
                    ["POL-002"],
                    [{"policy_id": "POL-002", "reason": "Routine in-person approval path applies."}],
                )
            ]
        }
    )
    output = review_case(_get_case("CASE-001"), adapter=adapter)
    assert output["decision"] == "APPROVE"
    assert output["policy_citations"][0]["policy_id"] == "POL-002"
    assert output["audit_log"]["retrieved_policies"] == ["POL-001", "POL-004", "POL-005", "POL-006", "POL-007", "POL-002"]


def test_recoverable_malformed_output_is_normalized_and_accepted(tmp_path: Path):
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                {
                    "decision": "APPROVE",
                    "confidence": 0.91,
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                    "unexpected": "ignore",
                }
            ]
        }
    )
    result = run_dataset(_write_cases(tmp_path, ["CASE-001"]), adapter=adapter)
    reviewed = result.outputs[0]
    assert reviewed.output.decision == Decision.APPROVE
    assert reviewed.normalization_applied is True
    assert "coerced_policy_citation_string_to_object" in reviewed.normalization_actions
    assert result.metadata["normalized_success_count"] == 1
    assert result.metadata["fallback_count"] == 0


def test_invalid_precedence_output_falls_back_to_safe_escalation():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-009": [
                _draft("APPROVE", 0.91, ["POL-001", "POL-005"], [{"policy_id": "POL-005", "reason": "bad"}]),
                _draft("APPROVE", 0.91, ["POL-001", "POL-005"], [{"policy_id": "POL-005", "reason": "bad again"}]),
            ]
        }
    )
    output = review_case(_get_case("CASE-009"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []


def test_missing_confidence_still_fails_and_falls_back():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                {
                    "decision": "APPROVE",
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                },
                {
                    "decision": "APPROVE",
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                },
            ]
        }
    )
    output = review_case(_get_case("CASE-001"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []


def test_missing_decision_still_fails_and_falls_back():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                {
                    "confidence": 0.91,
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                },
                {
                    "confidence": 0.91,
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                },
            ]
        }
    )
    output = review_case(_get_case("CASE-001"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []


def test_unretrieved_citation_still_fails_after_normalization():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                _draft("APPROVE", 0.91, ["POL-002"], ["POL-999"]),
                _draft("APPROVE", 0.91, ["POL-002"], ["POL-999"]),
            ]
        }
    )
    output = review_case(_get_case("CASE-001"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []


def test_missing_data_non_escalation_is_rejected_and_falls_back():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-014": [
                _draft("APPROVE", 0.82, ["POL-002"], [{"policy_id": "POL-002", "reason": "unsupported"}]),
                _draft("APPROVE", 0.82, ["POL-002"], [{"policy_id": "POL-002", "reason": "unsupported again"}]),
            ]
        }
    )
    output = review_case(_get_case("CASE-014"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []


def test_low_confidence_output_forces_escalation():
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                _draft(
                    "APPROVE",
                    0.55,
                    ["POL-002"],
                    [{"policy_id": "POL-002", "reason": "Routine in-person approval path applies."}],
                    uncertainties=["Merchant appears routine, but confidence is low."],
                )
            ]
        }
    )
    output = review_case(_get_case("CASE-001"), adapter=adapter)
    assert output["decision"] == "ESCALATE"
    assert output["policy_citations"] == []
    assert output["confidence"] == 0.55


def test_retry_then_success_records_normalization_retry_metadata(tmp_path: Path):
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                {"decision": "APPROVE", "matched_policies": "POL-002", "policy_citations": ["POL-002"]},
                {
                    "decision": "APPROVE",
                    "confidence": 0.92,
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                },
            ]
        }
    )
    result = run_dataset(_write_cases(tmp_path, ["CASE-001"]), adapter=adapter)
    reviewed = result.outputs[0]
    assert reviewed.output.decision == Decision.APPROVE
    assert reviewed.llm_attempts == 2
    assert reviewed.normalization_applied is True
    assert result.metadata["model_retry_count"] == 1
    assert result.metadata["normalized_retry_success_count"] == 1


def test_run_dataset_reports_model_and_fallback_counts_without_network():
    adapter = CaseAwareStubAdapter(_dataset_responses())
    result = run_dataset(str(ROOT / "cases.json"), adapter=adapter)
    assert result.total_cases == 15
    assert result.metadata["model_success_count"] == 15
    assert result.metadata["fallback_count"] == 0
    assert result.metadata["model_retry_count"] == 0
    assert result.metadata["normalized_success_count"] == 0
    assert result.metadata["hard_failure_count"] == 0
    assert any(item.output.decision == Decision.DENY for item in result.outputs)


def test_mixed_stress_dataset_reports_normalized_and_hard_failures(tmp_path: Path):
    adapter = CaseAwareStubAdapter(
        {
            "CASE-001": [
                {
                    "decision": "APPROVE",
                    "confidence": 0.91,
                    "policy_citations": ["POL-002"],
                    "matched_policies": "POL-002",
                }
            ],
            "CASE-009": [
                _draft("APPROVE", 0.91, ["POL-001", "POL-005"], [{"policy_id": "POL-005", "reason": "bad"}]),
                _draft("APPROVE", 0.91, ["POL-001", "POL-005"], [{"policy_id": "POL-005", "reason": "bad again"}]),
            ],
            "CASE-014": [
                _draft("ESCALATE", 0.52, ["POL-008"], [{"policy_id": "POL-008", "reason": "Missing field."}])
            ],
        }
    )
    result = run_dataset(_write_cases(tmp_path, ["CASE-001", "CASE-009", "CASE-014"]), adapter=adapter)
    assert result.metadata["model_success_count"] == 2
    assert result.metadata["normalized_success_count"] == 1
    assert result.metadata["fallback_count"] == 1
    assert result.metadata["hard_failure_count"] == 1
