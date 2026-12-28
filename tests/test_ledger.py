from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor

import pytest

from ledger_engine import Account, AccountType, ChartOfAccounts, LedgerEngine, LedgerError, NormalBalance
from ledger_engine.models import JournalEntry, Posting, decimal_value


def entry(**overrides):
    values = {
        "entry_id": "J-1",
        "timestamp": "2026-01-15T12:00:00Z",
        "idempotency_key": "key-1",
        "description": "mock transfer",
        "postings": [
            {"account": "CASH", "debit": "100.00"},
            {"account": "EQUITY", "credit": "100"},
        ],
    }
    values.update(overrides)
    return JournalEntry.from_dict(values)


def test_decimal_parser_rejects_float_nonfinite_and_bad_types():
    for value in (1.25, True, None, "NaN", "Infinity", [], {}):
        with pytest.raises(LedgerError):
            decimal_value(value, "amount")
    assert decimal_value("12.50", "amount") == Decimal("12.50")
    assert decimal_value(12, "amount") == Decimal("12")


def test_chart_normal_balance_matches_account_type():
    chart = ChartOfAccounts()
    assert chart.get("CASH").normal_balance is NormalBalance.DEBIT
    assert chart.get("EQUITY").normal_balance is NormalBalance.CREDIT
    with pytest.raises(ValueError, match="invalid normal balance"):
        ChartOfAccounts((Account("BAD", AccountType.ASSET, NormalBalance.CREDIT),))


def test_balanced_entry_posts_and_trial_balance_balances():
    ledger = LedgerEngine()
    posted = ledger.post_entry(entry())
    assert posted.entry_id == "J-1"
    trial = ledger.trial_balance()
    assert trial["balanced"] is True
    assert trial["total_debits"] == "100.00"
    assert trial["total_credits"] == "100"
    assert ledger.get_account_balance("CASH") == Decimal("100.00")
    assert ledger.get_account_balance("EQUITY") == Decimal("100")


def test_unbalanced_or_nonpositive_entry_fails_without_mutation():
    ledger = LedgerEngine()
    with pytest.raises(LedgerError, match="equal positive") as exc:
        ledger.post_entry(entry(postings=[{"account": "CASH", "debit": "10"},
                                          {"account": "EQUITY", "credit": "9"}]))
    assert exc.value.code == "UNBALANCED_ENTRY"
    with pytest.raises(LedgerError) as exc:
        ledger.post_entry(entry(postings=[{"account": "CASH", "debit": "0"}]))
    assert exc.value.code == "INVALID_POSTING"
    assert ledger.entries == ()


def test_posting_delta_maps_positive_to_debit_and_negative_to_credit():
    assert Posting.from_dict({"account": "CASH", "delta": "3"}).debit == Decimal("3")
    assert Posting.from_dict({"account": "CASH", "delta": "-3"}).credit == Decimal("3")


def test_idempotent_replay_returns_original_and_conflict_rejects():
    ledger = LedgerEngine()
    original = entry()
    assert ledger.post_entry(original) is original
    assert ledger.post_entry(entry()) is original
    with pytest.raises(LedgerError) as exc:
        ledger.post_entry(entry(description="different payload"))
    assert exc.value.code == "IDEMPOTENCY_CONFLICT"
    assert len(ledger.entries) == 1


def test_concurrent_identical_posts_append_once():
    ledger = LedgerEngine()
    candidate = entry()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(ledger.post_entry, [candidate] * 24))
    assert all(result is results[0] for result in results)
    assert len(ledger.entries) == 1


def test_reversal_appends_inverse_and_does_not_mutate_original():
    ledger = LedgerEngine()
    original = ledger.post_entry(entry())
    reversal = ledger.reverse_entry("J-1", "reverse-key")
    assert reversal.reversal_of == "J-1"
    assert reversal.postings == tuple(row.reversed() for row in original.postings)
    assert len(ledger.entries) == 2
    assert ledger.get_account_balance("CASH") == Decimal("0.00")
    assert ledger.trial_balance()["balanced"] is True
    assert ledger.reverse_entry("J-1", "reverse-key") is reversal
    with pytest.raises(LedgerError) as exc:
        ledger.reverse_entry("J-1", "second-reversal")
    assert exc.value.code == "ENTRY_ALREADY_REVERSED"


def test_unknown_account_and_naive_timestamp_fail_closed():
    ledger = LedgerEngine()
    with pytest.raises(LedgerError) as exc:
        ledger.post_entry(entry(postings=[{"account": "NOPE", "debit": "1"},
                                          {"account": "EQUITY", "credit": "1"}]))
    assert exc.value.code == "UNKNOWN_ACCOUNT"
    with pytest.raises(LedgerError) as exc:
        ledger.post_entry(entry(timestamp="2026-01-15T12:00:00"))
    assert exc.value.code == "INVALID_INPUT"


def test_unknown_account_balance_fails():
    with pytest.raises(LedgerError) as exc:
        LedgerEngine().get_account_balance("UNKNOWN")
    assert exc.value.code == "UNKNOWN_ACCOUNT"
