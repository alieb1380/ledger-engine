"""Strict Decimal-only journal schemas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any


class LedgerError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def decimal_value(value: Any, field: str, *, nonnegative: bool = False) -> Decimal:
    if isinstance(value, (bool, float)) or value is None or not isinstance(value, (str, int, Decimal)):
        raise LedgerError("INVALID_INPUT", f"{field} must be a decimal string or integer")
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError):
        raise LedgerError("INVALID_INPUT", f"{field} must be a finite decimal") from None
    if not result.is_finite() or (nonnegative and result < 0):
        raise LedgerError("INVALID_INPUT", f"{field} must be finite and nonnegative")
    return result


def _text(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LedgerError("INVALID_INPUT", f"{key} must be a nonempty string")
    return value.strip()


@dataclass(frozen=True)
class Posting:
    account: str
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        if not isinstance(self.account, str) or not self.account.strip():
            raise LedgerError("INVALID_INPUT", "posting account must be a nonempty string")
        if not isinstance(self.debit, Decimal) or not isinstance(self.credit, Decimal):
            raise LedgerError("INVALID_INPUT", "posting amounts must be Decimal values")
        if not self.debit.is_finite() or not self.credit.is_finite() or self.debit < 0 or self.credit < 0:
            raise LedgerError("INVALID_INPUT", "debit and credit must be finite and nonnegative")
        if (self.debit > 0) == (self.credit > 0):
            raise LedgerError("INVALID_POSTING", "exactly one of debit or credit must be positive")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Posting:
        if not isinstance(data, dict):
            raise LedgerError("INVALID_INPUT", "each posting must be an object")
        account = _text(data, "account")
        if "delta" in data:
            if "debit" in data or "credit" in data:
                raise LedgerError("INVALID_POSTING", "use delta or debit/credit, not both")
            delta = decimal_value(data["delta"], "delta")
            if delta == 0:
                raise LedgerError("INVALID_POSTING", "delta must be nonzero")
            return cls(account, debit=delta if delta > 0 else Decimal("0"),
                       credit=-delta if delta < 0 else Decimal("0"))
        debit = decimal_value(data.get("debit", "0"), "debit", nonnegative=True)
        credit = decimal_value(data.get("credit", "0"), "credit", nonnegative=True)
        return cls(account, debit, credit)

    def to_dict(self) -> dict[str, str]:
        return {"account": self.account, "debit": str(self.debit), "credit": str(self.credit)}

    def reversed(self) -> Posting:
        return Posting(self.account, self.credit, self.debit)


@dataclass(frozen=True)
class JournalEntry:
    entry_id: str
    timestamp: str
    idempotency_key: str
    description: str
    postings: tuple[Posting, ...]
    reversal_of: str | None = None

    def __post_init__(self) -> None:
        for name in ("entry_id", "timestamp", "idempotency_key", "description"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name).strip():
                raise LedgerError("INVALID_INPUT", f"{name} must be a nonempty string")
            object.__setattr__(self, name, getattr(self, name).strip())
        try:
            parsed = datetime.fromisoformat(self.timestamp.replace("Z", "+00:00"))
        except ValueError:
            raise LedgerError("INVALID_INPUT", "timestamp must be ISO 8601") from None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise LedgerError("INVALID_INPUT", "timestamp must include a timezone")
        if self.reversal_of is not None and (not isinstance(self.reversal_of, str) or
                                             not self.reversal_of.strip()):
            raise LedgerError("INVALID_INPUT", "reversal_of must be a nonempty string when supplied")
        if not isinstance(self.postings, tuple) or not all(isinstance(row, Posting) for row in self.postings):
            raise LedgerError("INVALID_INPUT", "postings must be an immutable tuple of Posting")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JournalEntry:
        if not isinstance(data, dict):
            raise LedgerError("INVALID_INPUT", "entry must be an object")
        raw_postings = data.get("postings")
        if not isinstance(raw_postings, list):
            raise LedgerError("INVALID_INPUT", "postings must be a list")
        reversal = data.get("reversal_of")
        if reversal is not None and (not isinstance(reversal, str) or not reversal.strip()):
            raise LedgerError("INVALID_INPUT", "reversal_of must be a nonempty string when supplied")
        return cls(_text(data, "entry_id"), _text(data, "timestamp"),
                   _text(data, "idempotency_key"), _text(data, "description"),
                   tuple(Posting.from_dict(row) for row in raw_postings), reversal)

    def canonical_payload(self) -> tuple[Any, ...]:
        return (self.entry_id, self.timestamp, self.description,
                tuple((row.account, row.debit, row.credit) for row in self.postings),
                self.reversal_of)

    def to_dict(self) -> dict[str, Any]:
        return {"entry_id": self.entry_id, "timestamp": self.timestamp,
                "idempotency_key": self.idempotency_key, "description": self.description,
                "postings": [row.to_dict() for row in self.postings],
                **({"reversal_of": self.reversal_of} if self.reversal_of else {})}
