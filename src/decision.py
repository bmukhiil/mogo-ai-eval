from __future__ import annotations

from typing import Any

from src.models import AgentOutput, Decision, LLMDecisionDraft, Outcome, PolicyRecord, TransactionCase
from src.validation import missing_critical_fields, utc_timestamp, validate_output_payload


FALLBACK_CONFIDENCE = 0.5
CONFIDENCE_THRESHOLD = 0.60


def build_final_output(
    decision: Decision,
    confidence: float,
    policy_citations: list[dict[str, Any]],
    retrieved_policy_ids: list[str],
) -> AgentOutput:
    return validate_output_payload(
        {
            "decision": decision.value,
            "confidence": confidence,
            "policy_citations": policy_citations,
            "audit_log": {
                "retrieved_policies": retrieved_policy_ids,
                "timestamp": utc_timestamp(),
            },
        }
    )


def build_fallback_output(
    retrieved_policy_ids: list[str],
    confidence: float = FALLBACK_CONFIDENCE,
) -> AgentOutput:
    return build_final_output(
        decision=Decision.ESCALATE,
        confidence=confidence,
        policy_citations=[],
        retrieved_policy_ids=retrieved_policy_ids,
    )


def precedence_decision_from_matches(
    matched_policy_ids: list[str],
    policies_by_id: dict[str, PolicyRecord],
    precedence: list[str],
) -> tuple[Decision | None, list[str]]:
    matched = [policy_id for policy_id in precedence if policy_id in matched_policy_ids]
    if not matched:
        return None, []
    winning_policy_id = matched[0]
    winning_outcome = Decision(policies_by_id[winning_policy_id].outcome.value)
    decisive = [policy_id for policy_id in matched if policies_by_id[policy_id].outcome == Outcome(winning_outcome.value)]
    return winning_outcome, decisive


def validate_llm_interpretation(
    draft: LLMDecisionDraft,
    case: TransactionCase,
    retrieved_policies: list[PolicyRecord],
    precedence: list[str],
) -> tuple[AgentOutput, dict[str, Any]]:
    retrieved_ids = [policy.policy_id for policy in retrieved_policies]
    policies_by_id = {policy.policy_id: policy for policy in retrieved_policies}
    matched_policy_ids = list(dict.fromkeys(draft.matched_policies))
    if not matched_policy_ids:
        raise ValueError("LLM returned no matched policies.")
    if any(policy_id not in policies_by_id for policy_id in matched_policy_ids):
        raise ValueError("LLM matched a policy that was not retrieved.")

    expected_decision, decisive_policy_ids = precedence_decision_from_matches(
        matched_policy_ids, policies_by_id, precedence
    )
    if expected_decision is None:
        raise ValueError("No supported decision could be derived from matched policies.")

    citation_ids = [citation.policy_id for citation in draft.policy_citations]
    if any(policy_id not in policies_by_id for policy_id in citation_ids):
        raise ValueError("LLM cited a policy that was not retrieved.")
    if any(policy_id not in matched_policy_ids for policy_id in citation_ids):
        raise ValueError("LLM cited a policy that it did not mark as matched.")

    if draft.decision != expected_decision:
        raise ValueError("LLM decision did not match precedence-resolved matched policies.")

    if any(Decision(policies_by_id[policy_id].outcome.value) != draft.decision for policy_id in citation_ids):
        raise ValueError("LLM cited a policy that does not support the chosen decision.")

    missing_fields = missing_critical_fields(case)
    if missing_fields:
        if draft.decision != Decision.ESCALATE:
            raise ValueError("Missing critical data must escalate.")
        if "POL-008" not in matched_policy_ids:
            raise ValueError("Missing critical data requires POL-008 to be matched.")

    final_decision = draft.decision
    final_citations = [citation.model_dump(mode="json") for citation in draft.policy_citations]
    forced_low_confidence = False
    if draft.confidence < CONFIDENCE_THRESHOLD:
        final_decision = Decision.ESCALATE
        forced_low_confidence = True
        if final_decision != draft.decision:
            final_citations = []
        elif not final_citations:
            final_citations = [citation.model_dump(mode="json") for citation in draft.policy_citations]

    output = build_final_output(
        decision=final_decision,
        confidence=draft.confidence,
        policy_citations=final_citations,
        retrieved_policy_ids=retrieved_ids,
    )
    metadata = {
        "matched_policies": matched_policy_ids,
        "decisive_policies": decisive_policy_ids,
        "uncertainties": draft.uncertainties,
        "decision_rationale": draft.decision_rationale,
        "forced_low_confidence": forced_low_confidence,
    }
    return output, metadata
