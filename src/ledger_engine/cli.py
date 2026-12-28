"""Offline JSON/table command line interface."""

import json
import sys
from pathlib import Path
from typing import Any

from .ledger import LedgerEngine
from .handoff import P3HandoffAdapter
from .models import LedgerError

USAGE = "usage: python -m ledger_engine.cli [--pretty] <input.json|-> (ops: post, reverse, trial_balance, account_balance, p3_handoff)"


def _reject(code: str, message: str, exit_code: int) -> int:
    print(json.dumps({"ok": False, "error_code": code, "message": message}, separators=(",", ":")))
    return exit_code


def _parse_float(_: str) -> None:
    raise LedgerError("INVALID_INPUT", "JSON floating point values are not accepted; use strings")


def _run(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise LedgerError("INVALID_INPUT", "input must be a JSON object")
    ledger = LedgerEngine()
    entries = payload.get("entries", [])
    if not isinstance(entries, list):
        raise LedgerError("INVALID_INPUT", "entries must be a list")
    for entry in entries:
        ledger.post_entry(entry)
    operation = payload.get("op", "post")
    if operation == "post":
        entry = payload.get("entry")
        if entry is None and "entries" not in payload:
            entry = payload
        if entry is None:
            raise LedgerError("INVALID_INPUT", "post operation requires entry")
        posted = ledger.post_entry(entry)
        return {"ok": True, "entry": posted.to_dict(), "trial_balance": ledger.trial_balance()}
    if operation == "p3_handoff":
        adapter = P3HandoffAdapter(ledger)
        if "decisions" in payload:
            decisions = payload["decisions"]
            if not isinstance(decisions, list) or not decisions:
                raise LedgerError("INVALID_INPUT", "decisions must be a nonempty list")
            posted_entries = [adapter.reserve(decision) for decision in decisions]
            return {"ok": True, "entries": [entry.to_dict() for entry in posted_entries],
                    "trial_balance": ledger.trial_balance(), "handoff_mode": "SIMULATED_RESERVATION"}
        decision = payload.get("decision")
        if decision is None:
            decision = {key: payload[key] for key in
                        ("approved", "order_id", "symbol", "quantity", "notional", "reason_codes")
                        if key in payload}
        posted = adapter.reserve(decision)
        return {"ok": True, "entry": posted.to_dict(), "trial_balance": ledger.trial_balance(),
                "handoff_mode": "SIMULATED_RESERVATION"}
    if operation == "reverse":
        entry_id = payload.get("entry_id")
        key = payload.get("idempotency_key")
        if not isinstance(entry_id, str) or not isinstance(key, str):
            raise LedgerError("INVALID_INPUT", "reverse requires entry_id and idempotency_key strings")
        reversed_entry = ledger.reverse_entry(entry_id, key)
        return {"ok": True, "entry": reversed_entry.to_dict(), "trial_balance": ledger.trial_balance()}
    if operation == "trial_balance":
        return {"ok": True, "trial_balance": ledger.trial_balance()}
    if operation == "account_balance":
        account = payload.get("account")
        if not isinstance(account, str):
            raise LedgerError("INVALID_INPUT", "account_balance requires account string")
        return {"ok": True, "account": account,
                "balance": str(ledger.get_account_balance(account)),
                "trial_balance": ledger.trial_balance()}
    raise LedgerError("INVALID_INPUT", f"unsupported operation: {operation}")


def _pretty(result: dict[str, Any]) -> str:
    if "entry" in result:
        entry = result["entry"]
        rows = ["LEDGER ENTRY", f"ID       {entry['entry_id']}", f"KEY      {entry['idempotency_key']}",
                f"TIME     {entry['timestamp']}", f"DETAIL   {entry['description']}", "",
                "ACCOUNT          DEBIT          CREDIT"]
        for posting in entry["postings"]:
            rows.append(f"{posting['account']:<16} {posting['debit']:>12} {posting['credit']:>14}")
    else:
        trial = result.get("trial_balance", {})
        rows = ["TRIAL BALANCE", "ACCOUNT          TYPE         NORMAL     BALANCE"]
        for account in trial.get("accounts", []):
            rows.append(f"{account['account']:<16} {account['account_type']:<12} "
                        f"{account['normal_balance']:<10} {account['balance']:>12}")
        rows.extend(["", f"TOTAL DEBITS  {trial.get('total_debits', '0')}",
                     f"TOTAL CREDITS {trial.get('total_credits', '0')}",
                     f"BALANCED      {trial.get('balanced', False)}"])
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if any(arg in {"-h", "--help"} for arg in args):
        print(USAGE)
        return 0
    pretty = False
    paths = []
    index = 0
    while index < len(args):
        if args[index] == "--pretty":
            pretty = True
        elif args[index].startswith("-") and args[index] != "-":
            return _reject("USAGE_ERROR", USAGE, 2)
        else:
            paths.append(args[index])
        index += 1
    if len(paths) != 1:
        return _reject("USAGE_ERROR", USAGE, 2)
    try:
        path = paths[0]
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
        payload = json.loads(raw.removeprefix("\ufeff"), parse_float=_parse_float)
        result = _run(payload)
    except LedgerError as exc:
        return _reject(exc.code, exc.message, 2 if exc.code == "INVALID_INPUT" else 1)
    except (OSError, json.JSONDecodeError, UnicodeError) as exc:
        return _reject("INVALID_JSON", str(exc), 2)
    except Exception:
        return _reject("INTERNAL_ERROR", "unexpected ledger error", 2)
    print(_pretty(result) if pretty else json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
