from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Decision(str, Enum):
    APPROVE = "APPROVE"
    DENY = "DENY"
    ESCALATE = "ESCALATE"


class Outcome(str, Enum):
    APPROVE = "APPROVE"
    DENY = "DENY"
    ESCALATE = "ESCALATE"


class MerchantCategory(str, Enum):
    GROCERIES = "groceries"
    GAS = "gas"
    PHARMACY = "pharmacy"
    RETAIL = "retail"
    ELECTRONICS = "electronics"
    LUXURY_GOODS = "luxury_goods"
    TRAVEL = "travel"
    GAMBLING = "gambling"
    DIGITAL_GOODS = "digital_goods"


class LocationChange(str, Enum):
    NONE = "none"
    MODERATE = "moderate"
    MAJOR = "major"


class AccountStatus(str, Enum):
    ACTIVE = "active"
    RESTRICTED = "restricted"
    FROZEN = "frozen"
    REPORTED_COMPROMISED = "reported_compromised"


class CardPresence(str, Enum):
    PRESENT = "present"
    NOT_PRESENT = "not_present"
    UNKNOWN = "unknown"


class TransactionAttributes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_amount: Optional[float] = None
    merchant_category: Optional[MerchantCategory] = None
    last_transaction_location_change: Optional[LocationChange] = None
    time_since_last_transaction_min: Optional[int] = None
    transactions_last_24hr: Optional[int] = None
    account_status: Optional[AccountStatus] = None
    card_presence: Optional[CardPresence] = None
    missing_fields: list[str] = Field(default_factory=list)

    @field_validator("missing_fields")
    @classmethod
    def normalize_missing_fields(cls, value: list[str]) -> list[str]:
        return sorted(set(value))


class TransactionCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    summary: str
    attributes: TransactionAttributes
    context_notes: list[str] = Field(default_factory=list)
    expected_decision: Optional[Decision] = None


class PolicyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str
    title: str
    rule: str
    outcome: Outcome
    purpose: str
    edge_case_note: Optional[str] = None
    raw_text: str


class PolicyCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_id: str
    reason: str


class AuditLog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retrieved_policies: list[str]
    timestamp: str


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    confidence: float = Field(ge=0.0, le=1.0)
    policy_citations: list[PolicyCitation]
    audit_log: AuditLog


class LLMDecisionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    confidence: float = Field(ge=0.0, le=1.0)
    policy_citations: list[PolicyCitation]
    audit_log: AuditLog
    matched_policies: list[str]
    decision_rationale: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)


class ReviewedCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    expected_decision: Optional[Decision]
    output: AgentOutput
    matched_policies: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    result_source: str
    llm_attempts: int = 0
    used_fallback: bool = False
    normalization_applied: bool = False
    normalization_actions: list[str] = Field(default_factory=list)
    validation_error_stage: str = ""


class EvaluationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_cases: int
    outputs: list[ReviewedCase]
    metadata: dict[str, Any] = Field(default_factory=dict)
