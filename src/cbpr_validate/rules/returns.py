"""pacs.004 PaymentReturn rules (CBPR-RTN-00x)."""

from __future__ import annotations

from cbpr_validate.codesets.loader import is_valid
from cbpr_validate.model.finding import Finding, Severity
from cbpr_validate.model.payment import Payment
from cbpr_validate.rules._return_amounts import grade_returned_amount
from cbpr_validate.rules.registry import register


def _is_return(payment: Payment) -> bool:
    return payment.message_type == "pacs.004"


@register
def cbpr_rtn_001_return_reason(payment: Payment) -> list[Finding]:
    """Return reason code must be in ExternalReturnReason1Code - ERROR."""
    if not _is_return(payment):
        return []
    findings: list[Finding] = []
    if payment.return_reason and not is_valid(
        "ExternalReturnReason1Code", payment.return_reason
    ):
        findings.append(
            Finding(
                rule_id="CBPR-RTN-001",
                severity=Severity.ERROR,
                message=(
                    f"Return reason '{payment.return_reason}' is not in "
                    f"ExternalReturnReason1Code"
                ),
                location="TxInf/RtrRsnInf/Rsn/Cd",
                remediation="Use a valid ExternalReturnReason1Code value",
                spec_reference="ExternalReturnReason1Code (ISO 20022 External Code Set)",
            )
        )
    return findings


@register
def cbpr_rtn_002_original_references(payment: Payment) -> list[Finding]:
    """The six mandatory original-reference fields must be present - ERROR."""
    if not _is_return(payment):
        return []
    required: list[tuple[str, object]] = [
        ("OrgnlMsgId", payment.orgnl_msg_id),
        ("OrgnlEndToEndId", payment.orgnl_end_to_end_id),
        ("OrgnlTxId", payment.orgnl_tx_id),
        ("OrgnlUETR", payment.orgnl_uetr),
        ("OrgnlIntrBkSttlmAmt", payment.orgnl_interbank_settlement_amount),
        ("OrgnlIntrBkSttlmDt", payment.orgnl_interbank_settlement_date),
    ]
    findings: list[Finding] = []
    for field, value in required:
        if not value:
            findings.append(
                Finding(
                    rule_id="CBPR-RTN-002",
                    severity=Severity.ERROR,
                    message=f"Mandatory original-reference field {field} is missing on the return",
                    location=f"TxInf/OrgnlTxRef/{field}",
                    remediation=f"Populate {field} from the original payment being returned",
                    spec_reference=(
                        "CBPR+ Usage Guidelines - pacs.004 PaymentReturn (original references)"
                    ),
                )
            )
    return findings


@register
def cbpr_rtn_003_returned_amount(payment: Payment) -> list[Finding]:
    """Returned amount vs the original amount the return quotes - INFO/WARN.

    Compares ``RtrdIntrBkSttlmAmt`` with this message's own
    ``OrgnlIntrBkSttlmAmt``. Graded exactly as correlation grades it against
    the real pacs.008 (see ``rules/_return_amounts.py``), so a message reads
    the same whether you validate it alone or correlate it:

      * same currency, returned lower  -> CBPR-RTN-003-RETURNED-LOWER (INFO):
        normal, the returning banks deduct their charges; the message says
        whether ChrgsInf reconciles.
      * same currency, returned higher -> CBPR-RTN-003-RETURNED-HIGHER (WARN):
        unusual, review.
      * different currencies           -> CBPR-RTN-003-FX (INFO): an FX return,
        not directly comparable.
      * same currency, equal           -> nothing.

    Before 1.3.0 a higher amount and a currency difference were ERRORs and an
    unreconciled shortfall a WARN. A missing original amount is not graded
    here: ``CBPR-RTN-002`` already reports it as a mandatory field.
    """
    if not _is_return(payment):
        return []
    original = payment.orgnl_interbank_settlement_amount
    returned = payment.returned_interbank_settlement_amount
    if original is None or returned is None:
        return []  # RTN-002 already flags missing original amount
    return grade_returned_amount(
        returned,
        original,
        payment.charges,
        rule_prefix="CBPR-RTN-003",
        label="the original amount quoted on this return",
        spec_reference="CBPR+ Usage Guidelines - pacs.004 returned amount",
    )


# CBPR-RTN-004 (ChrgsInf reconciliation, WARN) is RETIRED as of 1.3.0 and its
# id is reserved, not reused. Whether returned + charges reconciles is now
# stated inside CBPR-RTN-003-RETURNED-LOWER, which stays INFO either way: a
# charges-deducted return is normal, so an unreconciled breakdown is
# information for the reader, not a compliance warning.


@register
def cbpr_rtn_005_compensation(payment: Payment) -> list[Finding]:
    """Compensation/interest fields, if present, must be well-formed - INFO."""
    if not _is_return(payment):
        return []
    comp = payment.compensation_amount
    if comp is None:
        return []
    findings: list[Finding] = []
    if comp.value <= 0 or len(comp.currency) != 3:
        findings.append(
            Finding(
                rule_id="CBPR-RTN-005",
                severity=Severity.INFO,
                message=(
                    f"Compensation amount is not well-formed (value={comp.value}, "
                    f"currency={comp.currency})"
                ),
                location="TxInf/CompstnAmt",
                remediation="Provide a positive compensation amount with a 3-letter currency",
                spec_reference="CBPR+ Usage Guidelines - pacs.004 compensation/interest",
            )
        )
    return findings
