"""JSON-contract-only adapter for simulated P3 decisions."""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from threading import RLock
from typing import Any

from .ledger import LedgerEngine
from .models import JournalEntry, LedgerError, Posting, decimal_value


class P3HandoffAdapter:
    """Convert an approved simulation decision into an escrow reservation entry."""

    MODE = "RESERVATION"
    VERSION = "v1"

    def __init__(self, ledger: LedgerEngine) -> None:
        self.ledger = ledger
        self._lock = RLock()

    def reserve(self, decision: dict[str, Any]) -> JournalEntry:
        if not isinstance(decision, dict):
            raise LedgerError("INVALID_INPUT", "P3 decision must be a JSON object")
        if "approved" not in decision:
            raise LedgerError("INVALID_INPUT", "P3 decision requires approved")
        reasons = decision.get("reason_codes")
        if decision["approved"] is not True:
            raise LedgerError("HANDOFF_NOT_APPROVED", "P3 decision is not approved for simulated handoff")
        if not isinstance(reasons, list) or not all(isinstance(code, str) for code in reasons):
            raise LedgerError("INVALID_INPUT", "reason_codes must be a list of strings")
        if reasons:
            raise LedgerError("HANDOFF_NOT_APPROVED", "P3 decision has non-empty reason_codes")
        order_id = decision.get("order_id")
        symbol = decision.get("symbol")
        if not isinstance(order_id, str) or not order_id.strip():
            raise LedgerError("INVALID_INPUT", "order_id must be a nonempty string")
        if not isinstance(symbol, str) or not symbol.strip():
            raise LedgerError("INVALID_INPUT", "symbol must be a nonempty string")
        quantity = decimal_value(decision.get("quantity"), "quantity")
        notional = decimal_value(decision.get("notional"), "notional")
        if quantity <= 0 or notional <= 0:
            raise LedgerError("INVALID_INPUT", "quantity and notional must be positive")

        stable_identity = f"ledger-engine:{self.VERSION}:{self.MODE}:{order_id.strip()}"
        digest = hashlib.sha256(stable_identity.encode("utf-8")).hexdigest()
        key = f"p3:{self.MODE.lower()}:{self.VERSION}:{digest}"
        entry_id = f"RES-{digest[:20]}"
        with self._lock:
            prior = self.ledger.get_entry_by_idempotency_key(key)
            timestamp = prior.timestamp if prior is not None else datetime.now(timezone.utc).isoformat()
            entry = JournalEntry(
                entry_id=entry_id,
                timestamp=timestamp,
                idempotency_key=key,
                description=f"Simulated {self.MODE.lower()} for {symbol.strip()} order {order_id.strip()}",
                postings=(
                    Posting("ESCROW:ORDER_RESERVE", debit=notional),
                    Posting("CASH:AVAILABLE", credit=notional),
                ),
            )
            return self.ledger.post_entry(entry)
