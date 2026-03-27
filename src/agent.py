from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.decision import build_fallback_output, validate_llm_interpretation
from src.models import AgentOutput, EvaluationSummary, ReviewedCase, TransactionCase
from src.normalization import normalize_llm_draft_payload
from src.openrouter_adapter import OpenRouterAdapter
from src.retrieval import POLICY_ORDER, search_policies
from src.tracing import trace
from src.validation import parse_case, validate_llm_draft_payload

load_dotenv(ROOT_DIR / ".env")


def load_case_file(path: str) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(payload, list):
        if len(payload) == 1:
            return payload[0]
        raise ValueError("--case-file expects one case object, not a multi-case dataset.")
    return payload


def load_cases_file(path: str) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _resolve_adapter(
    adapter: Any | None,
    api_key: str | None,
    model: str | None,
    trace_enabled: bool,
) -> Any | None:
    if adapter is not None:
        return adapter
    live_api_key = api_key or os.getenv("OPENROUTER_API_KEY")
    if not live_api_key:
        return None
    live_adapter = OpenRouterAdapter(api_key=live_api_key, model=model, trace_enabled=trace_enabled)
    return live_adapter if live_adapter.is_available() else None


def _review_case_internal(
    case: dict[str, Any],
    api_key: str | None = None,
    model: str | None = None,
    adapter: Any | None = None,
    trace_enabled: bool = False,
) -> tuple[AgentOutput, dict[str, Any]]:
    parsed_case: TransactionCase = parse_case(case)
    trace(trace_enabled, f"Starting case={parsed_case.case_id}")

    try:
        retrieved_policies = search_policies(parsed_case)
    except Exception as exc:
        trace(trace_enabled, f"Retrieval failed for case={parsed_case.case_id}: {exc}")
        return build_fallback_output([]), {
            "matched_policies": [],
            "uncertainties": ["policy retrieval failed"],
            "result_source": "fallback",
            "llm_attempts": 0,
            "used_fallback": True,
            "normalization_applied": False,
            "normalization_actions": [],
            "validation_error_stage": "raw_parse",
        }

    retrieved_policy_ids = [policy.policy_id for policy in retrieved_policies]
    trace(trace_enabled, f"Retrieved policies for case={parsed_case.case_id}: {retrieved_policy_ids}")
    if not retrieved_policy_ids:
        return build_fallback_output([]), {
            "matched_policies": [],
            "uncertainties": ["no relevant policies were retrieved"],
            "result_source": "fallback",
            "llm_attempts": 0,
            "used_fallback": True,
            "normalization_applied": False,
            "normalization_actions": [],
            "validation_error_stage": "normalize",
        }

    resolved_adapter = _resolve_adapter(adapter, api_key, model, trace_enabled)
    if resolved_adapter is None:
        trace(trace_enabled, f"No adapter available for case={parsed_case.case_id}; returning fallback escalate")
        return build_fallback_output(retrieved_policy_ids), {
            "matched_policies": [],
            "uncertainties": ["llm adapter unavailable"],
            "result_source": "fallback",
            "llm_attempts": 0,
            "used_fallback": True,
            "normalization_applied": False,
            "normalization_actions": [],
            "validation_error_stage": "raw_parse",
        }

    last_error = "llm interpretation failed"
    last_stage = ""
    attempts = 0
    last_normalization_actions: list[str] = []
    for attempt in range(2):
        attempts = attempt + 1
        try:
            trace(trace_enabled, f"Model attempt {attempts}/2 for case={parsed_case.case_id}")
            candidate_payload = resolved_adapter.generate_structured_decision(
                case=parsed_case,
                retrieved_policies=retrieved_policies,
                precedence=POLICY_ORDER,
            )
        except Exception as exc:
            last_error = str(exc)
            last_stage = "raw_parse"
            trace(trace_enabled, f"Model attempt {attempts}/2 failed for case={parsed_case.case_id}: {exc}")
            continue

        try:
            normalized_payload, normalization_actions = normalize_llm_draft_payload(candidate_payload)
            last_normalization_actions = normalization_actions
            if normalization_actions:
                trace(
                    trace_enabled,
                    f"Applied normalization for case={parsed_case.case_id} attempt={attempts}: {normalization_actions}",
                )
        except Exception as exc:
            last_error = str(exc)
            last_stage = "normalize"
            trace(trace_enabled, f"Model attempt {attempts}/2 failed for case={parsed_case.case_id}: {exc}")
            continue

        try:
            draft = validate_llm_draft_payload(normalized_payload)
        except Exception as exc:
            last_error = str(exc)
            last_stage = "draft_validate"
            trace(trace_enabled, f"Model attempt {attempts}/2 failed for case={parsed_case.case_id}: {exc}")
            continue

        try:
            output, metadata = validate_llm_interpretation(
                draft=draft,
                case=parsed_case,
                retrieved_policies=retrieved_policies,
                precedence=POLICY_ORDER,
            )
            trace(trace_enabled, f"Completed case={parsed_case.case_id} with model-backed decision")
            return output, {
                "matched_policies": metadata["matched_policies"],
                "uncertainties": metadata["uncertainties"],
                "result_source": "model",
                "llm_attempts": attempts,
                "used_fallback": False,
                "normalization_applied": bool(normalization_actions),
                "normalization_actions": normalization_actions,
                "validation_error_stage": "",
            }
        except Exception as exc:
            last_error = str(exc)
            last_stage = "interpretation_validate"
            trace(trace_enabled, f"Model attempt {attempts}/2 failed for case={parsed_case.case_id}: {exc}")

    trace(trace_enabled, f"Falling back to safe escalation for case={parsed_case.case_id}")
    return build_fallback_output(retrieved_policy_ids), {
        "matched_policies": [],
        "uncertainties": [last_error],
        "result_source": "fallback",
        "llm_attempts": attempts,
        "used_fallback": True,
        "normalization_applied": bool(last_normalization_actions),
        "normalization_actions": last_normalization_actions,
        "validation_error_stage": last_stage,
    }


def review_case(
    case: dict[str, Any],
    api_key: str | None = None,
    model: str | None = None,
    adapter: Any | None = None,
    trace_enabled: bool = False,
) -> dict[str, Any]:
    output, _metadata = _review_case_internal(
        case,
        api_key=api_key,
        model=model,
        adapter=adapter,
        trace_enabled=trace_enabled,
    )
    return output.model_dump(mode="json")


def review_cases(
    cases: list[dict[str, Any]],
    api_key: str | None = None,
    model: str | None = None,
    adapter: Any | None = None,
    trace_enabled: bool = False,
) -> list[dict[str, Any]]:
    return [
        review_case(case, api_key=api_key, model=model, adapter=adapter, trace_enabled=trace_enabled)
        for case in cases
    ]


def run_dataset(
    cases_path: str = "cases.json",
    api_key: str | None = None,
    model: str | None = None,
    adapter: Any | None = None,
    trace_enabled: bool = False,
) -> EvaluationSummary:
    raw_cases = load_cases_file(cases_path)
    outputs: list[ReviewedCase] = []
    model_success_count = 0
    model_retry_count = 0
    fallback_count = 0
    normalized_success_count = 0
    normalized_retry_success_count = 0
    hard_failure_count = 0

    trace(trace_enabled, f"Running dataset from {cases_path} with {len(raw_cases)} cases")
    for raw_case in raw_cases:
        case = parse_case(raw_case)
        output, metadata = _review_case_internal(
            raw_case,
            api_key=api_key,
            model=model,
            adapter=adapter,
            trace_enabled=trace_enabled,
        )
        if metadata["result_source"] == "model":
            model_success_count += 1
            if metadata["normalization_applied"]:
                normalized_success_count += 1
                if metadata["llm_attempts"] > 1:
                    normalized_retry_success_count += 1
        if metadata["llm_attempts"] > 1:
            model_retry_count += metadata["llm_attempts"] - 1
        if metadata["used_fallback"]:
            fallback_count += 1
            hard_failure_count += 1
        outputs.append(
            ReviewedCase(
                case_id=case.case_id,
                expected_decision=case.expected_decision,
                output=output,
                matched_policies=metadata["matched_policies"],
                uncertainties=metadata["uncertainties"],
                result_source=metadata["result_source"],
                llm_attempts=metadata["llm_attempts"],
                used_fallback=metadata["used_fallback"],
                normalization_applied=metadata["normalization_applied"],
                normalization_actions=metadata["normalization_actions"],
                validation_error_stage=metadata["validation_error_stage"],
            )
        )
    trace(trace_enabled, "Finished dataset run")
    return EvaluationSummary(
        total_cases=len(outputs),
        outputs=outputs,
        metadata={
            "model_success_count": model_success_count,
            "model_retry_count": model_retry_count,
            "fallback_count": fallback_count,
            "normalized_success_count": normalized_success_count,
            "normalized_retry_success_count": normalized_retry_success_count,
            "hard_failure_count": hard_failure_count,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the transaction review agent.")
    parser.add_argument("--case-file", help="Path to a single case JSON file.")
    parser.add_argument("--cases", default="cases.json", help="Path to a list of cases JSON file.")
    parser.add_argument("--api-key", help="OpenRouter API key override.")
    parser.add_argument("--model", help="OpenRouter model override.")
    parser.add_argument("--trace", action="store_true", help="Print progress tracing to stderr.")
    args = parser.parse_args()

    if args.case_file:
        case = load_case_file(args.case_file)
        print(json.dumps(review_case(case, api_key=args.api_key, model=args.model, trace_enabled=args.trace), indent=2))
        return

    result = run_dataset(args.cases, api_key=args.api_key, model=args.model, trace_enabled=args.trace)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
