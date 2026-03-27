from __future__ import annotations

from typing import Any


ALLOWED_TOP_LEVEL_FIELDS = {
    "decision",
    "confidence",
    "policy_citations",
    "audit_log",
    "matched_policies",
    "decision_rationale",
    "uncertainties",
}


def _normalize_policy_citations(raw_value: Any, actions: list[str]) -> Any:
    if isinstance(raw_value, str):
        actions.append("coerced_policy_citations_string_to_list")
        raw_value = [raw_value]
    if not isinstance(raw_value, list):
        return raw_value

    normalized: list[Any] = []
    for item in raw_value:
        if isinstance(item, str):
            normalized.append({"policy_id": item, "reason": ""})
            actions.append("coerced_policy_citation_string_to_object")
            continue
        if isinstance(item, dict):
            citation: dict[str, Any] = {}
            if "policy_id" in item:
                citation["policy_id"] = item["policy_id"]
            if "reason" in item:
                citation["reason"] = item["reason"]
            else:
                citation["reason"] = ""
                actions.append("filled_missing_policy_citation_reason")
            normalized.append(citation)
            if set(item) - {"policy_id", "reason"}:
                actions.append("dropped_extra_policy_citation_fields")
            continue
        normalized.append(item)
    return normalized


def _normalize_matched_policies(raw_value: Any, actions: list[str]) -> Any:
    if isinstance(raw_value, str):
        actions.append("coerced_matched_policies_string_to_list")
        return [raw_value]
    if isinstance(raw_value, list):
        normalized: list[Any] = []
        changed = False
        for item in raw_value:
            if isinstance(item, str):
                normalized.append(item)
            else:
                normalized.append(str(item))
                changed = True
        if changed:
            actions.append("coerced_matched_policy_values_to_strings")
        return normalized
    return raw_value


def _normalize_string_list(raw_value: Any, field_name: str, actions: list[str]) -> list[Any]:
    if raw_value is None:
        actions.append(f"filled_missing_{field_name}")
        return []
    if isinstance(raw_value, str):
        actions.append(f"coerced_{field_name}_string_to_list")
        return [raw_value]
    if isinstance(raw_value, list):
        normalized: list[Any] = []
        changed = False
        for item in raw_value:
            if isinstance(item, str):
                normalized.append(item)
            else:
                normalized.append(str(item))
                changed = True
        if changed:
            actions.append(f"coerced_{field_name}_values_to_strings")
        return normalized
    return raw_value


def _normalize_audit_log(raw_value: Any, actions: list[str]) -> dict[str, Any]:
    if not isinstance(raw_value, dict):
        actions.append("filled_missing_audit_log")
        raw_value = {}
    normalized: dict[str, Any] = {}
    if "retrieved_policies" in raw_value:
        normalized["retrieved_policies"] = _normalize_string_list(
            raw_value["retrieved_policies"], "audit_log_retrieved_policies", actions
        )
    else:
        normalized["retrieved_policies"] = []
        actions.append("filled_missing_audit_log_retrieved_policies")
    if "timestamp" in raw_value:
        normalized["timestamp"] = raw_value["timestamp"]
    else:
        normalized["timestamp"] = ""
        actions.append("filled_missing_audit_log_timestamp")
    if set(raw_value) - {"retrieved_policies", "timestamp"}:
        actions.append("dropped_extra_audit_log_fields")
    return normalized


def normalize_llm_draft_payload(raw_payload: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    if not isinstance(raw_payload, dict):
        raise ValueError("LLM draft payload must be a JSON object.")

    actions: list[str] = []
    normalized: dict[str, Any] = {}

    dropped_fields = sorted(set(raw_payload) - ALLOWED_TOP_LEVEL_FIELDS)
    if dropped_fields:
        actions.append("dropped_unknown_top_level_fields")

    for field_name in ALLOWED_TOP_LEVEL_FIELDS:
        if field_name not in raw_payload:
            continue
        normalized[field_name] = raw_payload[field_name]

    if "policy_citations" in normalized:
        normalized["policy_citations"] = _normalize_policy_citations(normalized["policy_citations"], actions)
    if "matched_policies" in normalized:
        normalized["matched_policies"] = _normalize_matched_policies(normalized["matched_policies"], actions)

    normalized["audit_log"] = _normalize_audit_log(normalized.get("audit_log"), actions)
    normalized["decision_rationale"] = _normalize_string_list(
        normalized.get("decision_rationale"), "decision_rationale", actions
    )
    normalized["uncertainties"] = _normalize_string_list(
        normalized.get("uncertainties"), "uncertainties", actions
    )

    return normalized, list(dict.fromkeys(actions))
