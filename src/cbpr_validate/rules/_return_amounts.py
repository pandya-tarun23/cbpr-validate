"""Grade a pacs.004 returned amount against the amount it returns.

Shared by two callers that ask the same payments question from different
vantage points:

* ``rules/returns.py`` (``CBPR-RTN-003-*``) - one message on its own: the
  returned amount against the original amount the return *quotes*
  (``OrgnlIntrBkSttlmAmt``).
* ``match/matcher.py`` (``CBPR-COR-003-*``) - correlation: the returned amount
  against the *actual* settlement amount of the original pacs.008.

The grading (SME-specified, v1.3.0):

* same currency, equal          -> no finding
* same currency, returned lower -> INFO. Normal: the returning banks deduct
  their charges. If ChrgsInf is present we say whether returned + charges (same
  currency only) reconciles to the reference, and show the difference if not.
  It stays INFO either way - an unreconciled shortfall is worth seeing, not a
  reason to call the return non-compliant.
* same currency, returned higher -> WARN. Unusual; review.
* different currencies          -> INFO. An FX return (recalculated at the
  current rate) - the two amounts are not directly comparable.

All arithmetic is ``Decimal``; a float never touches an amount.
"""

from __future__ import annotations

from decimal import Decimal

from cbpr_validate.model.finding import Finding, Severity
from cbpr_validate.model.payment import Amount, ChargeInfo

RETURNED_LOCATION = "TxInf/RtrdIntrBkSttlmAmt"


def _charges_note(
    returned: Amount, reference: Amount, charges: list[ChargeInfo] | None, label: str
) -> tuple[str, bool]:
    """The reconciliation sentence for a lower return, and whether it reconciles."""
    amounts = [c.amount for c in charges or [] if c.amount is not None]
    same = [a.value for a in amounts if a.currency == returned.currency]
    other = len(amounts) - len(same)
    ccy = returned.currency

    if not amounts:
        note, reconciles = " No ChrgsInf provided to reconcile the difference.", False
    elif not same:
        note, reconciles = f" No ChrgsInf in {ccy} to reconcile the difference.", False
    else:
        total_charges = sum(same, Decimal("0"))
        total = returned.value + total_charges
        reconciles = total == reference.value
        prefix = f" Returned {returned.value} + charges {total_charges} = {total} {ccy}"
        if reconciles:
            note = f"{prefix} reconciles to {label}."
        else:
            gap = abs(reference.value - total)
            note = f"{prefix} does not reconcile to {label} (difference {gap} {ccy})."

    if other:
        note += f" {other} charge(s) in other currencies not included."
    return note, reconciles


def grade_returned_amount(
    returned: Amount,
    reference: Amount,
    charges: list[ChargeInfo] | None,
    *,
    rule_prefix: str,
    label: str,
    spec_reference: str,
) -> list[Finding]:
    """Findings for one returned amount against its reference amount.

    ``rule_prefix`` is ``CBPR-COR-003`` or ``CBPR-RTN-003``; the case suffix
    (``-RETURNED-LOWER`` / ``-RETURNED-HIGHER`` / ``-FX``) is appended so every
    case has its own stable rule id. ``label`` names the reference amount in
    the message ("the original", or "the original amount quoted on this
    return").
    """
    if returned.currency != reference.currency:
        return [
            Finding(
                rule_id=f"{rule_prefix}-FX",
                severity=Severity.INFO,
                message=(
                    f"FX return - returned amount {returned.value} {returned.currency} and "
                    f"{label} {reference.value} {reference.currency} are in different "
                    f"currencies and are not directly comparable"
                ),
                location=RETURNED_LOCATION,
                remediation=None,
                spec_reference=spec_reference,
            )
        ]

    ccy = returned.currency
    if returned.value > reference.value:
        return [
            Finding(
                rule_id=f"{rule_prefix}-RETURNED-HIGHER",
                severity=Severity.WARN,
                message=(
                    f"Returned amount {returned.value} {ccy} exceeds {label} "
                    f"{reference.value} {ccy} in the same currency - unusual, review"
                ),
                location=RETURNED_LOCATION,
                remediation=(
                    "Check why the return settles for more than the original; a "
                    "same-currency over-return is unusual"
                ),
                spec_reference=spec_reference,
            )
        ]

    if returned.value < reference.value:
        difference = reference.value - returned.value
        note, reconciles = _charges_note(returned, reference, charges, label)
        return [
            Finding(
                rule_id=f"{rule_prefix}-RETURNED-LOWER",
                severity=Severity.INFO,
                message=(
                    f"Returned amount {returned.value} {ccy} is lower than {label} "
                    f"{reference.value} {ccy} - charges deducted (difference "
                    f"{difference} {ccy}).{note}"
                ),
                location=RETURNED_LOCATION,
                remediation=(
                    None
                    if reconciles
                    else "Disclose every deducted charge in ChrgsInf so the amounts reconcile"
                ),
                spec_reference=spec_reference,
            )
        ]

    return []  # same currency, equal: nothing to say
