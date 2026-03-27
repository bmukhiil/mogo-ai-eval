# Design Notes

## How the system works
The system is split into four components with clear ownership.

The first component is input validation. Python validates the case schema, normalizes enums and lists, and flags missing or unusable critical fields before the model is asked to do any work.

The second component is retrieval. A lightweight local retrieval layer reads `policies.md` and selects a bounded set of relevant policies using structured case fields plus a small amount of keyword matching over `context_notes`. This keeps the model grounded in a narrow policy set rather than the full file.

The third component is LLM interpretation. The model receives the case facts, the retrieved policy text, and the policy precedence order. Its job is to infer which retrieved policies match, decide the outcome from those matches, assign a confidence score, and produce a structured draft response with citations and rationale.

The fourth component is post-LLM enforcement. Python normalizes small schema issues in the draft, validates it against the internal schema, checks that matched policies and citations were actually retrieved, verifies that the final decision is consistent with precedence, applies the low-confidence escalation rule, and then emits the final public JSON output. If the draft is invalid twice, the system returns a safe fallback `ESCALATE`.

This structure keeps the model responsible for interpretation and policy application, while keeping correctness, schema discipline, and failure handling in deterministic code.

## When and why the system escalates
The system escalates whenever automated action is not justified safely. That includes three main situations.

The first is policy-driven escalation: if the retrieved policies indicate a strong anomaly, such as a major short-time location jump, a very large purchase, a risky activity pattern, or missing critical information, the final result should be `ESCALATE`.

The second is uncertainty-driven escalation: if the model returns low confidence, if the case contains conflicting or ambiguous evidence, or if the retrieved policies do not clearly support `APPROVE` or `DENY`, the system escalates rather than guessing.

The third is reliability-driven escalation: if retrieval fails, the model output is malformed, required inference fields are missing, citations are unsupported, or the draft still fails validation after one retry, Python returns a safe fallback `ESCALATE`.

## Biggest failure case
The biggest residual failure mode is retrieval miss. Because the system intentionally restricts the model to the retrieved policy set, a missed policy cannot be recovered later by the LLM. That is a deliberate tradeoff: the design favors bounded, inspectable reasoning over open-ended guessing.

In practice, that means the highest-risk error is not "the model invents a rule," but "the wrong policy set is retrieved, so the model never sees the right rule." The system handles that safely by preferring escalation over unsupported approval or denial, but retrieval quality is still the most important dependency for overall correctness.

## One thing I would improve with more time
I would improve the confidence score.

Right now confidence is useful as a guardrail, but it is still largely a model-produced signal, and the live runs show it can be too saturated. For example, messy `POL-008` cases can still come back with very high confidence even though those are exactly the kinds of cases that should feel operationally less certain. With more time, I would calibrate confidence against observed system behavior rather than relying mostly on the model's self-assessment. The simplest version would be to blend model confidence with deterministic risk factors such as retrieval breadth, malformed-data presence, retry count, and whether normalization was required. That would make confidence more consistent, more defensible, and more useful as an actual escalation control rather than just another output field.
