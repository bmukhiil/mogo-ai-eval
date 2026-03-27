from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from src.models import AgentOutput, CardPresence, LLMDecisionDraft, TransactionCase


ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

CRITICAL_FIELDS = {
    "transaction_amount",
    "merchant_category",
    "last_transaction_location_change",
    "time_since_last_transaction_min",
    "transactions_last_24hr",
    "account_status",
    "card_presence",
}


def parse_case(raw_case: dict[str, Any]) -> TransactionCase:
    return TransactionCase.model_validate(raw_case)


def missing_critical_fields(case: TransactionCase) -> list[str]:
    attrs = case.attributes
    missing = set(attrs.missing_fields).intersection(CRITICAL_FIELDS)
    for field_name in CRITICAL_FIELDS:
        value = getattr(attrs, field_name, None)
        if value is None:
            missing.add(field_name)
    if attrs.card_presence == CardPresence.UNKNOWN:
        missing.add("card_presence")
    if attrs.transaction_amount is not None and attrs.transaction_amount < 0:
        missing.add("transaction_amount")
    if attrs.time_since_last_transaction_min is not None and attrs.time_since_last_transaction_min < 0:
        missing.add("time_since_last_transaction_min")
    if attrs.transactions_last_24hr is not None and attrs.transactions_last_24hr < 0:
        missing.add("transactions_last_24hr")
    return sorted(missing)


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def validate_output_payload(payload: dict[str, Any]) -> AgentOutput:
    return AgentOutput.model_validate(payload)


def validate_llm_draft_payload(payload: dict[str, Any]) -> LLMDecisionDraft:
    return LLMDecisionDraft.model_validate(payload)
