from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from src.models import CardPresence, LocationChange, MerchantCategory, PolicyRecord, TransactionCase
from src.validation import missing_critical_fields


ROOT_DIR = Path(__file__).resolve().parents[1]
POLICIES_PATH = ROOT_DIR / "policies.md"
POLICY_ORDER = [
    "POL-001",
    "POL-008",
    "POL-004",
    "POL-005",
    "POL-006",
    "POL-007",
    "POL-002",
    "POL-003",
]
ROUTINE_IN_PERSON = {
    MerchantCategory.GROCERIES,
    MerchantCategory.GAS,
    MerchantCategory.PHARMACY,
    MerchantCategory.RETAIL,
}
ROUTINE_REMOTE = ROUTINE_IN_PERSON | {MerchantCategory.DIGITAL_GOODS}
SENSITIVE_MERCHANTS = {
    MerchantCategory.ELECTRONICS,
    MerchantCategory.LUXURY_GOODS,
    MerchantCategory.TRAVEL,
    MerchantCategory.GAMBLING,
}
CONTEXT_KEYWORDS = {
    "merchant_sensitive": {
        "electronics",
        "laptop",
        "iphone",
        "designer",
        "luxury",
        "travel",
        "airline",
        "casino",
        "gambling",
        "boutique",
    },
    "travel_context": {
        "airport",
        "flight",
        "airline",
        "hotel",
        "itinerary",
        "travel notice",
        "boarding",
    },
}


def _parse_policy_block(block: str) -> PolicyRecord:
    lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
    policy_id = lines[0].replace("##", "").strip()
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip().lower()] = value.strip()
    return PolicyRecord(
        policy_id=policy_id,
        title=fields["title"],
        rule=fields["rule"],
        outcome=fields["outcome"],
        purpose=fields["purpose"],
        edge_case_note=fields.get("edge case note"),
        raw_text="\n".join(lines),
    )


@lru_cache(maxsize=1)
def load_policies() -> dict[str, PolicyRecord]:
    text = POLICIES_PATH.read_text(encoding="utf-8")
    blocks = [chunk.strip() for chunk in text.split("\n## ") if chunk.strip()]
    policies: dict[str, PolicyRecord] = {}
    for index, block in enumerate(blocks):
        normalized = block if index == 0 and block.startswith("## ") else f"## {block}"
        if "Title:" not in normalized:
            continue
        policy = _parse_policy_block(normalized)
        policies[policy.policy_id] = policy
    if len(policies) != 8:
        raise ValueError(f"Expected 8 policies, found {len(policies)}")
    return policies


def build_query_tags(case: TransactionCase) -> set[str]:
    attrs = case.attributes
    tags: set[str] = set()
    if attrs.account_status is not None:
        tags.add(f"account_{attrs.account_status.value}")
    if attrs.transaction_amount is not None:
        amount = attrs.transaction_amount
        if amount <= 75:
            tags.add("amount_le_75")
        if amount <= 150:
            tags.add("amount_le_150")
        if amount > 1000:
            tags.add("amount_gt_1000")
        if amount > 2000:
            tags.add("amount_gt_2000")
    if attrs.last_transaction_location_change is not None:
        tags.add(f"location_{attrs.last_transaction_location_change.value}")
    if attrs.time_since_last_transaction_min is not None:
        if attrs.time_since_last_transaction_min < 60:
            tags.add("time_lt_60")
        if attrs.time_since_last_transaction_min >= 180:
            tags.add("time_ge_180")
    if attrs.transactions_last_24hr is not None:
        if attrs.transactions_last_24hr > 8:
            tags.add("activity_gt_8")
        if attrs.transactions_last_24hr <= 5:
            tags.add("activity_le_5")
        if attrs.transactions_last_24hr <= 3:
            tags.add("activity_le_3")
    if attrs.card_presence is not None:
        tags.add(f"card_{attrs.card_presence.value}")
    if attrs.merchant_category in SENSITIVE_MERCHANTS:
        tags.add("merchant_sensitive")
    if attrs.merchant_category in ROUTINE_REMOTE:
        tags.add("merchant_remote_routine")
    notes_text = " ".join(case.context_notes).lower()
    for tag, keywords in CONTEXT_KEYWORDS.items():
        if any(keyword in notes_text for keyword in keywords):
            tags.add(tag)
    if re.search(r"\bremote\b|\bonline\b|\bdigital\b", notes_text):
        tags.add("context_remote")
    if missing_critical_fields(case):
        tags.add("missing_critical_field")
    return tags


def _has_fields(case: TransactionCase, field_names: list[str]) -> bool:
    attrs = case.attributes
    return all(getattr(attrs, field_name, None) is not None for field_name in field_names)


def search_policies(case: TransactionCase) -> list[PolicyRecord]:
    policies = load_policies()
    attrs = case.attributes
    tags = build_query_tags(case)
    selected: set[str] = set()

    if attrs.account_status is not None:
        selected.add("POL-001")
    if "missing_critical_field" in tags:
        selected.add("POL-008")
    if attrs.last_transaction_location_change is not None or attrs.time_since_last_transaction_min is not None:
        selected.add("POL-004")
    if attrs.transaction_amount is not None:
        selected.add("POL-005")
    if (
        attrs.transactions_last_24hr is not None
        or attrs.card_presence == CardPresence.NOT_PRESENT
        or attrs.last_transaction_location_change in {LocationChange.MODERATE, LocationChange.MAJOR}
        or "context_remote" in tags
    ):
        selected.add("POL-006")
    if (
        attrs.merchant_category in SENSITIVE_MERCHANTS
        or attrs.merchant_category is not None
        or "merchant_sensitive" in tags
    ):
        selected.add("POL-007")
    if (
        _has_fields(
            case,
            [
                "transaction_amount",
                "merchant_category",
                "last_transaction_location_change",
                "time_since_last_transaction_min",
                "transactions_last_24hr",
                "account_status",
                "card_presence",
            ],
        )
        and attrs.card_presence == CardPresence.PRESENT
        and attrs.merchant_category in ROUTINE_IN_PERSON
    ):
        selected.add("POL-002")
    if (
        _has_fields(
            case,
            [
                "transaction_amount",
                "merchant_category",
                "last_transaction_location_change",
                "transactions_last_24hr",
                "account_status",
                "card_presence",
            ],
        )
        and attrs.card_presence == CardPresence.NOT_PRESENT
        and attrs.merchant_category in ROUTINE_REMOTE
    ):
        selected.add("POL-003")

    return [policies[policy_id] for policy_id in POLICY_ORDER if policy_id in selected]
