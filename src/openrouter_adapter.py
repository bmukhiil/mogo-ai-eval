from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openrouter import OpenRouter

from src.models import LLMDecisionDraft, PolicyRecord, TransactionCase
from src.tracing import trace


ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

DEFAULT_MODEL = "xiaomi/mimo-v2-pro"


class OpenRouterAdapter:
    def __init__(self, api_key: str | None = None, model: str | None = None, trace_enabled: bool = False) -> None:
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self.model = model or os.getenv("OPENROUTER_MODEL") or DEFAULT_MODEL
        self.trace_enabled = trace_enabled
        self.client = OpenRouter(api_key=self.api_key) if self.api_key else None

    def is_available(self) -> bool:
        return self.client is not None

    def generate_structured_decision(
        self,
        case: TransactionCase,
        retrieved_policies: list[PolicyRecord],
        precedence: list[str],
    ) -> dict[str, Any]:
        if self.client is None:
            raise RuntimeError("OpenRouter API key is not configured.")

        trace(
            self.trace_enabled,
            f"Calling OpenRouter model={self.model} for case={case.case_id} with retrieved={len(retrieved_policies)}",
        )
        response = self.client.chat.send(
            model=self.model,
            temperature=0,
            max_tokens=1200,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "transaction_review_draft",
                    "strict": True,
                    "schema": LLMDecisionDraft.model_json_schema(),
                },
            },
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the policy interpretation layer for a regulated transaction review system. "
                        "Read the case facts and retrieved policy text, decide which retrieved policies match, then apply the provided precedence order. "
                        "You must return exactly one JSON object that conforms to the required schema. "
                        "Never omit required fields. Never return prose, markdown, code fences, comments, or explanations outside the JSON object. "
                        "Do not invent rules, do not cite policies that were not retrieved, and do not rely on unstated knowledge. "
                        "Use context_notes only as supporting evidence for interpreting the case. "
                        "Python may repair minor formatting issues like citation strings or empty audit placeholders, but it will reject drafts that omit core inference fields such as decision, confidence, matched_policies, or policy support. "
                        "If the case is ambiguous, missing critical data, or confidence is below 0.60, choose ESCALATE."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "case": case.model_dump(mode="json"),
                            "retrieved_policies": [policy.model_dump(mode="json") for policy in retrieved_policies],
                            "precedence": precedence,
                            "confidence_threshold": 0.60,
                            "instructions": [
                                "Return only the JSON object defined by the schema.",
                                "You must include all required top-level fields: decision, confidence, policy_citations, audit_log, matched_policies, decision_rationale, uncertainties.",
                                "decision must be exactly one of APPROVE, DENY, or ESCALATE.",
                                "confidence must be a number between 0.0 and 1.0 and must always be present.",
                                "matched_policies must be an array of retrieved policy IDs whose rules match the case; do not return a string here.",
                                "decision must follow the highest-precedence matched policy outcome.",
                                "policy_citations must be an array of objects with exactly two keys: policy_id and reason.",
                                "Each policy_citations[].policy_id must come from matched_policies and support the final decision.",
                                "If you escalate only because confidence is below threshold and no escalation policy directly supports the escalation, policy_citations may be an empty array.",
                                "audit_log must always be present as an object with retrieved_policies and timestamp keys.",
                                "Set audit_log.retrieved_policies to an empty array because Python will populate audit data.",
                                "Set audit_log.timestamp to an empty string because Python will populate it.",
                                "decision_rationale must be an array of short strings grounded in the case and retrieved policies.",
                                "uncertainties must be an array of short strings, or an empty array if none exist.",
                                "Do not collapse arrays into strings. Do not return policy_citations as plain strings.",
                            ],
                        }
                    ),
                },
            ],
        )
        trace(self.trace_enabled, f"Received OpenRouter response for case={case.case_id}")
        content = response.choices[0].message.content
        if isinstance(content, str):
            return json.loads(content)
        if isinstance(content, list):
            text_parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and "text" in item:
                    text_parts.append(str(item["text"]))
                else:
                    text_parts.append(str(item))
            return json.loads("".join(text_parts))
        raise ValueError("OpenRouter returned an unsupported message content shape.")
