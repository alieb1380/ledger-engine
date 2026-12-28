"""Append-only in-memory ledger with balanced posting and idempotency checks."""

from datetime import datetime, timezone
from decimal import Decimal
from threading import RLock
from typing import Any

from .chart import ChartOfAccounts, NormalBalance
from .models import JournalEntry, LedgerError


class LedgerEngine:
    def __init__(self, chart: ChartOfAccounts | None = None) -> None:
        self.chart = chart or ChartOfAccounts()
        self._entries: list[JournalEntry] = []
        self._by_id: dict[str, JournalEntry] = {}
        self._idempotency: dict[str, tuple[tuple[Any, ...], JournalEntry]] = {}
        self._lock = RLock()

    @property
    def entries(self) -> tuple[JournalEntry, ...]:
        with self._lock:
            return tuple(self._entries)

    def get_entry_by_idempotency_key(self, idempotency_key: str) -> JournalEntry | None:
        with self._lock:
            stored = self._idempotency.get(idempotency_key)
            return None if stored is None else stored[1]

    def post_entry(self, entry: JournalEntry | dict[str, Any]) -> JournalEntry:
        candidate = entry if isinstance(entry, JournalEntry) else JournalEntry.from_dict(entry)
        with self._lock:
            replay = self._idempotency.get(candidate.idempotency_key)
            if replay is not None:
                old_payload, old_entry = replay
                if old_payload != candidate.canonical_payload():
                    raise LedgerError("IDEMPOTENCY_CONFLICT", "idempotency key was reused with a different payload")
                return old_entry
            if candidate.entry_id in self._by_id:
                raise LedgerError("ENTRY_ID_EXISTS", "entry_id already exists")
            debit_total = Decimal("0")
            credit_total = Decimal("0")
            for posting in candidate.postings:
                if self.chart.get(posting.account) is None:
                    raise LedgerError("UNKNOWN_ACCOUNT", f"unknown account: {posting.account}")
                debit_total += posting.debit
                credit_total += posting.credit
            if debit_total <= 0 or credit_total <= 0 or debit_total != credit_total:
                raise LedgerError("UNBALANCED_ENTRY", "entry must have equal positive debit and credit totals")
            self._entries.append(candidate)
            self._by_id[candidate.entry_id] = candidate
            self._idempotency[candidate.idempotency_key] = (candidate.canonical_payload(), candidate)
            return candidate

    def reverse_entry(self, entry_id: str, idempotency_key: str) -> JournalEntry:
        with self._lock:
            original = self._by_id.get(entry_id)
            if original is None:
                raise LedgerError("ENTRY_NOT_FOUND", f"entry not found: {entry_id}")
            existing = self._idempotency.get(idempotency_key)
            if existing is not None:
                prior = existing[1]
                if prior.reversal_of == entry_id:
                    return prior
                raise LedgerError("IDEMPOTENCY_CONFLICT", "idempotency key was used for another entry")
            if any(row.reversal_of == entry_id for row in self._entries):
                raise LedgerError("ENTRY_ALREADY_REVERSED", f"entry already reversed: {entry_id}")
            reversal = JournalEntry(
                entry_id=f"REV-{entry_id}",
                timestamp=datetime.now(timezone.utc).isoformat(),
                idempotency_key=idempotency_key,
                description=f"Reversal of {entry_id}",
                postings=tuple(posting.reversed() for posting in original.postings),
                reversal_of=entry_id,
            )
            return self.post_entry(reversal)

    def get_account_balance(self, account: str) -> Decimal:
        metadata = self.chart.get(account)
        if metadata is None:
            raise LedgerError("UNKNOWN_ACCOUNT", f"unknown account: {account}")
        with self._lock:
            signed = sum((row.debit - row.credit for entry in self._entries
                          for row in entry.postings if row.account == account), Decimal("0"))
        return signed if metadata.normal_balance is NormalBalance.DEBIT else -signed

    def trial_balance(self) -> dict[str, Any]:
        with self._lock:
            rows = []
            total_debits = Decimal("0")
            total_credits = Decimal("0")
            for account in self.chart.all():
                debit = sum((posting.debit for entry in self._entries for posting in entry.postings
                             if posting.account == account.code), Decimal("0"))
                credit = sum((posting.credit for entry in self._entries for posting in entry.postings
                              if posting.account == account.code), Decimal("0"))
                total_debits += debit
                total_credits += credit
                signed = debit - credit
                balance = signed if account.normal_balance is NormalBalance.DEBIT else -signed
                rows.append({"account": account.code, "account_type": account.account_type.value,
                             "normal_balance": account.normal_balance.value, "balance": str(balance)})
            return {"accounts": rows, "total_debits": str(total_debits),
                    "total_credits": str(total_credits), "balanced": total_debits == total_credits}
