"""Return amount rules (v1.3.0): pacs.004 amounts vs the original.

One synthetic pacs.008 / pacs.004 pair per row of the SME rules table, plus the
ChrgsInf reconciliation cases. Dummy parties and made-up BICs/IBANs only.

Correlation (``CBPR-COR-003-*``) compares the return with the *actual* original
pacs.008; the single-message rules (``CBPR-RTN-003-*``) compare the return with
the original amount it quotes about itself.
"""

from __future__ import annotations

from decimal import Decimal

from cbpr_validate.match import correlate
from cbpr_validate.model.finding import Finding, Severity
from cbpr_validate.model.payment import Amount, ChargeInfo
from cbpr_validate.parsers.pacs004 import parse_pacs004
from cbpr_validate.parsers.pacs008 import parse_pacs008
from cbpr_validate.rules._return_amounts import grade_returned_amount

UETR = "5a5a5a5a-1b1b-4c2c-8d3d-4e4e4e4e4e4e"

ORIGINAL = f"""<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08">
  <FIToFICstmrCdtTrf>
    <GrpHdr><MsgId>RTNTEST-008-1</MsgId><CreDtTm>2026-11-02T09:00:00+00:00</CreDtTm>
      <NbOfTxs>1</NbOfTxs><SttlmInf><SttlmMtd>INDA</SttlmMtd></SttlmInf></GrpHdr>
    <CdtTrfTxInf>
      <PmtId><InstrId>RTNTEST-1</InstrId><EndToEndId>E2E-RTNTEST-1</EndToEndId>
        <TxId>TX-RTNTEST-1</TxId><UETR>{UETR}</UETR></PmtId>
      <IntrBkSttlmAmt Ccy="EUR">1000.00</IntrBkSttlmAmt>
      <IntrBkSttlmDt>2026-11-02</IntrBkSttlmDt>
      <ChrgBr>SHAR</ChrgBr>
      <InstgAgt><FinInstnId><BICFI>ARDTGB2LXXX</BICFI></FinInstnId></InstgAgt>
      <InstdAgt><FinInstnId><BICFI>BRMBDEFFXXX</BICFI></FinInstnId></InstdAgt>
      <Dbtr><Nm>Ardent Finance</Nm></Dbtr>
      <DbtrAcct><Id><IBAN>GB00ARDT00000012345678</IBAN></Id></DbtrAcct>
      <DbtrAgt><FinInstnId><BICFI>ARDTGB2LXXX</BICFI></FinInstnId></DbtrAgt>
      <CdtrAgt><FinInstnId><BICFI>BRMBDEFFXXX</BICFI></FinInstnId></CdtrAgt>
      <Cdtr><Nm>Bramble Trading Ltd</Nm></Cdtr>
      <CdtrAcct><Id><IBAN>DE00BRMB00000087654321</IBAN></Id></CdtrAcct>
    </CdtTrfTxInf>
  </FIToFICstmrCdtTrf>
</Document>
""".encode()


def _return(
    returned: str = "1000.00 EUR",
    echo: str | None = "1000.00 EUR",
    charges: tuple[str, ...] = (),
) -> bytes:
    """A pacs.004 returning ORIGINAL. Amounts are 'value CCY' strings."""

    def amt(tag: str, text: str) -> str:
        value, ccy = text.split()
        return f'<{tag} Ccy="{ccy}">{value}</{tag}>'

    echo_xml = amt("OrgnlIntrBkSttlmAmt", echo) if echo else ""
    charges_xml = "".join(
        f"<ChrgsInf>{amt('Amt', c)}"
        "<Agt><FinInstnId><BICFI>BRMBDEFFXXX</BICFI></FinInstnId></Agt></ChrgsInf>"
        for c in charges
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.004.001.09">
  <PmtRtr>
    <GrpHdr><MsgId>RTNTEST-004-1</MsgId><CreDtTm>2026-11-05T09:00:00+00:00</CreDtTm>
      <NbOfTxs>1</NbOfTxs><SttlmInf><SttlmMtd>INDA</SttlmMtd></SttlmInf></GrpHdr>
    <TxInf>
      <RtrId>RTNTEST-RTR-1</RtrId>
      <OrgnlGrpInf><OrgnlMsgId>RTNTEST-008-1</OrgnlMsgId>
        <OrgnlMsgNmId>pacs.008.001.08</OrgnlMsgNmId></OrgnlGrpInf>
      <OrgnlEndToEndId>E2E-RTNTEST-1</OrgnlEndToEndId>
      <OrgnlTxId>TX-RTNTEST-1</OrgnlTxId>
      <OrgnlUETR>{UETR}</OrgnlUETR>
      {echo_xml}
      <OrgnlIntrBkSttlmDt>2026-11-02</OrgnlIntrBkSttlmDt>
      {amt("RtrdIntrBkSttlmAmt", returned)}
      <IntrBkSttlmDt>2026-11-05</IntrBkSttlmDt>
      <ChrgBr>SHAR</ChrgBr>
      <InstgAgt><FinInstnId><BICFI>BRMBDEFFXXX</BICFI></FinInstnId></InstgAgt>
      <InstdAgt><FinInstnId><BICFI>ARDTGB2LXXX</BICFI></FinInstnId></InstdAgt>
      <RtrRsnInf><Rsn><Cd>CANC</Cd></Rsn></RtrRsnInf>
      {charges_xml}
    </TxInf>
  </PmtRtr>
</Document>
""".encode()


def _correlate_amounts(xml: bytes) -> tuple[bool, list[Finding]]:
    """(is_consistent, amount findings) for the return against ORIGINAL."""
    result = correlate(parse_pacs004(xml), parse_pacs008(ORIGINAL))
    assert result.matched, "fixture must link on UETR"
    amount_findings = [f for f in result.mismatches if f.rule_id.startswith("CBPR-COR-003-")]
    # The echoed references are correct in every fixture; only amounts may differ.
    assert all(f.rule_id != "CBPR-COR-003" for f in result.mismatches)
    return result.is_consistent, amount_findings


def _ids(findings: list[Finding]) -> list[tuple[str, Severity]]:
    return [(f.rule_id, f.severity) for f in findings]


# --------------------------------------------------------------------------
# CBPR-COR-003-* : one row of the rules table per test
# --------------------------------------------------------------------------


def test_cor_echo_amount_differs_is_error() -> None:
    consistent, findings = _correlate_amounts(_return(echo="1000.50 EUR"))
    assert _ids(findings) == [("CBPR-COR-003-ECHO-MISMATCH", Severity.ERROR)]
    assert not consistent
    assert "Original amount echo does not match the original payment" in findings[0].message
    assert "1000.50 EUR" in findings[0].message and "1000.00 EUR" in findings[0].message


def test_cor_echo_currency_differs_is_error() -> None:
    consistent, findings = _correlate_amounts(
        _return(echo="1000.00 USD", returned="1000.00 EUR")
    )
    assert _ids(findings) == [("CBPR-COR-003-ECHO-MISMATCH", Severity.ERROR)]
    assert not consistent


def test_cor_echo_absent_is_info() -> None:
    consistent, findings = _correlate_amounts(_return(echo=None))
    assert _ids(findings) == [("CBPR-COR-003-ECHO-ABSENT", Severity.INFO)]
    assert consistent
    assert "only the returned amount could be compared" in findings[0].message


def test_cor_returned_equal_has_no_finding() -> None:
    consistent, findings = _correlate_amounts(_return())
    assert findings == []
    assert consistent


def test_cor_returned_lower_without_charges_is_info() -> None:
    consistent, findings = _correlate_amounts(_return(returned="990.00 EUR"))
    assert _ids(findings) == [("CBPR-COR-003-RETURNED-LOWER", Severity.INFO)]
    assert consistent
    message = findings[0].message
    assert "charges deducted (difference 10.00 EUR)" in message
    assert "No ChrgsInf provided" in message


def test_cor_returned_lower_charges_reconcile() -> None:
    consistent, findings = _correlate_amounts(
        _return(returned="990.00 EUR", charges=("6.00 EUR", "4.00 EUR"))
    )
    assert _ids(findings) == [("CBPR-COR-003-RETURNED-LOWER", Severity.INFO)]
    assert consistent
    assert "Returned 990.00 + charges 10.00 = 1000.00 EUR reconciles to the original" in (
        findings[0].message
    )
    assert findings[0].remediation is None


def test_cor_returned_lower_charges_do_not_reconcile_shows_difference() -> None:
    consistent, findings = _correlate_amounts(
        _return(returned="990.00 EUR", charges=("1.00 EUR",))
    )
    assert _ids(findings) == [("CBPR-COR-003-RETURNED-LOWER", Severity.INFO)]
    assert consistent  # stays INFO either way
    assert (
        "Returned 990.00 + charges 1.00 = 991.00 EUR does not reconcile to the original "
        "(difference 9.00 EUR)"
    ) in findings[0].message
    assert findings[0].remediation is not None


def test_cor_charges_in_another_currency_are_not_added() -> None:
    _, findings = _correlate_amounts(
        _return(returned="990.00 EUR", charges=("6.00 EUR", "5.00 USD"))
    )
    message = findings[0].message
    assert "charges 6.00 = 996.00 EUR does not reconcile" in message
    assert "1 charge(s) in other currencies not included" in message


def test_cor_only_foreign_currency_charges() -> None:
    _, findings = _correlate_amounts(_return(returned="990.00 EUR", charges=("10.00 USD",)))
    message = findings[0].message
    assert "No ChrgsInf in EUR to reconcile the difference" in message
    assert "1 charge(s) in other currencies not included" in message


def test_cor_returned_higher_same_currency_is_warn_and_still_consistent() -> None:
    consistent, findings = _correlate_amounts(_return(returned="1200.00 EUR"))
    assert _ids(findings) == [("CBPR-COR-003-RETURNED-HIGHER", Severity.WARN)]
    assert consistent  # only an ERROR breaks consistency
    assert "unusual, review" in findings[0].message


def test_cor_fx_return_is_info() -> None:
    consistent, findings = _correlate_amounts(_return(returned="1080.00 USD"))
    assert _ids(findings) == [("CBPR-COR-003-FX", Severity.INFO)]
    assert consistent
    assert "FX return" in findings[0].message
    assert "not directly comparable" in findings[0].message


def test_cor_wrong_echo_and_lower_return_report_both() -> None:
    # The returned amount is compared with the ACTUAL original, never the echo.
    consistent, findings = _correlate_amounts(
        _return(echo="1000.50 EUR", returned="990.00 EUR", charges=("10.00 EUR",))
    )
    assert _ids(findings) == [
        ("CBPR-COR-003-ECHO-MISMATCH", Severity.ERROR),
        ("CBPR-COR-003-RETURNED-LOWER", Severity.INFO),
    ]
    assert "reconciles to the original" in findings[1].message
    assert not consistent


def test_cor_emitted_text_is_ascii() -> None:
    _, findings = _correlate_amounts(
        _return(echo="1000.50 EUR", returned="990.00 EUR", charges=("1.00 EUR", "2 USD"))
    )
    for finding in findings:
        for text in (finding.message, finding.remediation or "", finding.spec_reference or ""):
            assert text.isascii()


# --------------------------------------------------------------------------
# The shared grader itself: Decimal-exact, never float
# --------------------------------------------------------------------------


def _eur(value: str) -> Amount:
    return Amount(value=Decimal(value), currency="EUR")


def test_grader_reconciles_exactly_with_decimal() -> None:
    # 0.10 + 0.20 == 0.30 only in Decimal; a float sum would be 0.30000000000000004.
    charges = [ChargeInfo(amount=_eur("0.10")), ChargeInfo(amount=_eur("0.20"))]
    (finding,) = grade_returned_amount(
        _eur("99.70"), _eur("100.00"), charges,
        rule_prefix="X", label="the original", spec_reference="spec",
    )
    assert "Returned 99.70 + charges 0.30 = 100.00 EUR reconciles" in finding.message


def test_grader_ignores_charge_entries_without_an_amount() -> None:
    (finding,) = grade_returned_amount(
        _eur("90.00"), _eur("100.00"), [ChargeInfo(amount=None)],
        rule_prefix="X", label="the original", spec_reference="spec",
    )
    assert "No ChrgsInf provided" in finding.message
