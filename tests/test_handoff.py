from decimal import Decimal

import pytest

from ledger_engine import LedgerEngine, LedgerError, P3HandoffAdapter


def decision(**changes):
    value = {
        "approved": True,
        "order_id": "P3-ORDER-77",
        "symbol": "MOCK-USD",
        "quantity": "2.5",
        "notional": "250",
        "reason_codes": [],
    }
    value.update(changes)
    return value


def test_approved_handoff_posts_balanced_reservation():
    ledger = LedgerEngine()
    entry = P3HandoffAdapter(ledger).reserve(decision())
    assert entry.idempotency_key.startswith("p3:reservation:v1:")
    assert entry.postings[0].account == "ESCROW:ORDER_RESERVE"
    assert entry.postings[0].debit == Decimal("250")
    assert entry.postings[1].account == "CASH:AVAILABLE"
    assert entry.postings[1].credit == Decimal("250")
    assert ledger.trial_balance()["balanced"] is True


@pytest.mark.parametrize("payload", [decision(approved=False), decision(reason_codes=["MAX_LEVERAGE_EXCEEDED"])])
def test_rejected_or_nonempty_reasons_fail_closed_without_posting(payload):
    ledger = LedgerEngine()
    with pytest.raises(LedgerError) as exc:
        P3HandoffAdapter(ledger).reserve(payload)
    assert exc.value.code == "HANDOFF_NOT_APPROVED"
    assert ledger.entries == ()


def test_duplicate_payload_replays_same_reservation():
    ledger = LedgerEngine()
    adapter = P3HandoffAdapter(ledger)
    original = adapter.reserve(decision())
    replay = adapter.reserve(decision())
    assert replay is original
    assert len(ledger.entries) == 1


def test_changed_payload_for_same_order_id_conflicts():
    ledger = LedgerEngine()
    adapter = P3HandoffAdapter(ledger)
    adapter.reserve(decision())
    with pytest.raises(LedgerError) as exc:
        adapter.reserve(decision(quantity="3", notional="300"))
    assert exc.value.code == "IDEMPOTENCY_CONFLICT"
    assert len(ledger.entries) == 1
