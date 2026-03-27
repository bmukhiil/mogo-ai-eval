# Credit Card Transaction Review Policies

## POL-001
Title: Blocked account transactions must be denied
Rule: If account_status is restricted, frozen, or reported_compromised, deny the transaction.
Outcome: DENY
Edge case note: Even if the transaction otherwise looks routine, a blocked account still results in denial.
Purpose: Defines the hard-stop deny path.

## POL-002
Title: Routine in-person transactions may be approved
Rule: If account_status is active, transaction_amount is 150 or less, merchant_category is one of groceries, gas, pharmacy, or retail, last_transaction_location_change is none or moderate, time_since_last_transaction_min is at least 180 when the location change is moderate, transactions_last_24hr is 5 or less, card_presence is present, and missing_fields is empty, approve the transaction.
Outcome: APPROVE
Edge case note: A moderate location change is still approvable only when enough time has passed since the prior transaction.
Purpose: Defines a clear positive approval path for normal in-person behavior.

## POL-003
Title: Routine remote transactions may be approved
Rule: If account_status is active, transaction_amount is 75 or less, merchant_category is one of groceries, gas, pharmacy, retail, or digital_goods, last_transaction_location_change is none, transactions_last_24hr is 3 or less, card_presence is not_present, and missing_fields is empty, approve the transaction.
Outcome: APPROVE
Edge case note: Remote transactions are only auto-approved when the amount is low and there is no location anomaly.
Purpose: Prevents every remote transaction from escalating.

## POL-004
Title: Major location changes in a short time require escalation
Rule: If last_transaction_location_change is major and time_since_last_transaction_min is less than 60, escalate the transaction.
Outcome: ESCALATE
Edge case note: A major location change after a longer gap may still need other policies, but this one applies only to the short-time pattern.
Purpose: Captures the strongest location anomaly pattern.

## POL-005
Title: Extremely large transactions require escalation
Rule: If transaction_amount is greater than 2000, escalate the transaction.
Outcome: ESCALATE
Edge case note: A very large transaction may still be legitimate, but it should not be auto-approved.
Purpose: Creates one clear severe single-signal escalation path.

## POL-006
Title: High activity combined with another risk signal requires escalation
Rule: If transactions_last_24hr is greater than 8 and at least one of the following is true, escalate the transaction: card_presence is not_present; last_transaction_location_change is moderate or major; transaction_amount is greater than 1000.
Outcome: ESCALATE
Edge case note: High activity alone does not trigger escalation under this policy without an additional risk signal.
Purpose: Implements soft-risk combination logic.

## POL-007
Title: Sensitive merchant context combined with another risk signal requires escalation
Rule: If merchant_category is one of electronics, luxury_goods, travel, or gambling, and at least one of the following is true, escalate the transaction: transaction_amount is greater than 1000; card_presence is not_present; last_transaction_location_change is moderate or major.
Outcome: ESCALATE
Edge case note: A sensitive merchant category by itself is not enough to escalate under this policy.
Purpose: Ensures merchant context matters, but not by itself.

## POL-008
Title: Missing critical information requires escalation
Rule: If missing_fields contains any critical field needed to evaluate the transaction, escalate the transaction. Critical fields are transaction_amount, merchant_category, last_transaction_location_change, time_since_last_transaction_min, transactions_last_24hr, account_status, and card_presence.
Outcome: ESCALATE
Edge case note: Unknown or unusable values for a critical field should be treated the same as missing information.
Purpose: Implements the reliability guardrail required by the assignment.
