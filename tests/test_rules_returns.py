from cbpr_validate.model.finding import Severity
from cbpr_validate.parsers.pacs004 import parse_pacs004
from cbpr_validate.rules.registry import run_all


def _pacs004(
    *,
    reason: str = "CANC",
    orgnl_amt: str = "1000.00",
    rtrd_amt: str = "990.00",
    ccy: str = "USD",
    charges: str = '<ChrgsInf><Amt Ccy="USD">10.00</Amt></ChrgsInf>',
    drop: str = "",
    compensation: str = "",
) -> bytes:
    rows = {
        "OrgnlMsgId": "<OrgnlGrpInf><OrgnlMsgId>MSG-1</OrgnlMsgId></OrgnlGrpInf>",
        "OrgnlEndToEndId": "<OrgnlEndToEndId>E2E-1</OrgnlEndToEndId>",
        "OrgnlTxId": "<OrgnlTxId>TX-1</OrgnlTxId>",
        "OrgnlUETR": "<OrgnlUETR>34343434-3434-4434-8434-343434343434</OrgnlUETR>",
        "OrgnlIntrBkSttlmAmt": (
            f'<OrgnlIntrBkSttlmAmt Ccy="{ccy}">{orgnl_amt}</OrgnlIntrBkSttlmAmt>'
        ),
        "OrgnlIntrBkSttlmDt": "<OrgnlIntrBkSttlmDt>2026-07-01</OrgnlIntrBkSttlmDt>",
    }
    if drop:
        rows.pop(drop)
    body = "".join(rows.values())
    return f"""
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pacs.004.001.09">
  <PmtRtr>
    <TxInf>
      {body}
      <RtrdIntrBkSttlmAmt Ccy="{ccy}">{rtrd_amt}</RtrdIntrBkSttlmAmt>
      <RtrRsnInf><Rsn><Cd>{reason}</Cd></Rsn></RtrRsnInf>
      {charges}
      {compensation}
    </TxInf>
  </PmtRtr>
</Document>
""".encode()


def test_rtn_clean_return_has_no_errors_or_warnings() -> None:
    # 990.00 returned + 10.00 charges against 1000.00: the normal charges-deducted
    # return. Only an INFO from RTN-003 since 1.3.0; nothing at WARN or above.
    result = run_all(parse_pacs004(_pacs004()))
    rtn = [f for f in result.findings if f.rule_id.startswith("CBPR-RTN-")]
    assert [(f.rule_id, f.severity) for f in rtn] == [
        ("CBPR-RTN-003-RETURNED-LOWER", Severity.INFO)
    ]


def test_rtn_001_fires_on_invalid_return_reason() -> None:
    result = run_all(parse_pacs004(_pacs004(reason="ZZZZ")))
    rtn001 = [f for f in result.findings if f.rule_id == "CBPR-RTN-001"]
    assert rtn001
    assert all(f.severity == Severity.ERROR for f in rtn001)


def test_rtn_002_fires_on_missing_original_reference() -> None:
    result = run_all(parse_pacs004(_pacs004(drop="OrgnlEndToEndId")))
    rtn002 = [f for f in result.findings if f.rule_id == "CBPR-RTN-002"]
    assert rtn002, "RTN-002 must fire when an original-reference field is absent"
    assert all(f.severity == Severity.ERROR for f in rtn002)
    assert any("OrgnlEndToEndId" in f.message for f in rtn002)


def _rtn003(xml: bytes) -> list[tuple[str, Severity]]:
    findings = run_all(parse_pacs004(xml)).findings
    return [(f.rule_id, f.severity) for f in findings if f.rule_id.startswith("CBPR-RTN-003")]


def _rtn003_message(xml: bytes) -> str:
    findings = run_all(parse_pacs004(xml)).findings
    (finding,) = [f for f in findings if f.rule_id.startswith("CBPR-RTN-003")]
    return finding.message


def test_rtn_003_equal_amounts_have_no_finding() -> None:
    assert _rtn003(_pacs004(rtrd_amt="1000.00", charges="")) == []


def test_rtn_003_lower_without_charges_is_info() -> None:
    # Before 1.3.0: WARN (unexplained shortfall).
    xml = _pacs004(rtrd_amt="990.00", charges="")
    assert _rtn003(xml) == [("CBPR-RTN-003-RETURNED-LOWER", Severity.INFO)]
    message = _rtn003_message(xml)
    assert "lower than the original amount quoted on this return 1000.00 USD" in message
    assert "No ChrgsInf provided" in message


def test_rtn_003_lower_with_reconciling_charges_says_so() -> None:
    message = _rtn003_message(_pacs004())
    assert "Returned 990.00 + charges 10.00 = 1000.00 USD reconciles" in message


def test_rtn_003_lower_with_unreconciled_charges_stays_info() -> None:
    # Before 1.3.0: CBPR-RTN-004 WARN. Now the same fact, inside an INFO.
    charges = '<ChrgsInf><Amt Ccy="USD">5.00</Amt></ChrgsInf>'
    xml = _pacs004(rtrd_amt="990.00", charges=charges)
    assert _rtn003(xml) == [("CBPR-RTN-003-RETURNED-LOWER", Severity.INFO)]
    assert "does not reconcile" in _rtn003_message(xml)
    assert "(difference 5.00 USD)" in _rtn003_message(xml)


def test_rtn_003_higher_same_currency_is_warn() -> None:
    # Before 1.3.0: ERROR.
    xml = _pacs004(orgnl_amt="1000.00", rtrd_amt="1200.00", charges="")
    assert _rtn003(xml) == [("CBPR-RTN-003-RETURNED-HIGHER", Severity.WARN)]
    assert run_all(parse_pacs004(xml)).is_compliant


def test_rtn_003_currency_difference_is_an_fx_return() -> None:
    # Before 1.3.0: ERROR.
    xml = _pacs004(ccy="USD")
    xml = xml.replace(b'<RtrdIntrBkSttlmAmt Ccy="USD">', b'<RtrdIntrBkSttlmAmt Ccy="EUR">')
    assert _rtn003(xml) == [("CBPR-RTN-003-FX", Severity.INFO)]
    assert "FX return" in _rtn003_message(xml)


def test_rtn_003_skips_when_original_amount_missing() -> None:
    # RTN-002 owns the missing mandatory field; RTN-003 does not pile on.
    assert _rtn003(_pacs004(drop="OrgnlIntrBkSttlmAmt")) == []


def test_rtn_004_is_retired() -> None:
    charges = '<ChrgsInf><Amt Ccy="USD">5.00</Amt></ChrgsInf>'
    result = run_all(parse_pacs004(_pacs004(rtrd_amt="990.00", charges=charges)))
    assert not any(f.rule_id == "CBPR-RTN-004" for f in result.findings)


def test_rtn_005_fires_on_malformed_compensation() -> None:
    comp = '<CompstnAmt Ccy="USD">-5.00</CompstnAmt>'
    result = run_all(parse_pacs004(_pacs004(compensation=comp)))
    rtn005 = [f for f in result.findings if f.rule_id == "CBPR-RTN-005"]
    assert rtn005
    assert all(f.severity == Severity.INFO for f in rtn005)


def test_rtn_rules_do_not_run_on_non_return() -> None:
    # A pacs.004 rule set must stay silent for other message types.
    from cbpr_validate.model.payment import Payment

    result = run_all(Payment(message_type="pacs.008"))
    assert not any(f.rule_id.startswith("CBPR-RTN") for f in result.findings)
