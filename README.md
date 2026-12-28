# Ledger Engine (P4)

Standalone offline double-entry journal for simulated accounting events. No live broker/exchange APIs, network calls, credentials, or persistence are used.

## Run

Python 3.11+ is required. From this directory:

```bash
python -m pip install -e '.[dev]'
python -m ledger_engine.cli --help
python -m ledger_engine.cli fixtures/sample_entry.json
python -m pytest -v
```

CLI input is JSON from a path or stdin (`-`). JSON decimal values must be strings or integers; JSON floats are rejected. Default output is JSON and `--pretty` selects a table. Exit code 0 means success, 1 means a ledger rejection/conflict, and 2 means invalid input or CLI usage.

## Invariants

- All monetary input and calculations use `Decimal`.
- Each entry has positive total debits and credits, with exact equality.
- Journal entries are immutable and append-only. `reverse_entry` appends an inverse entry.
- Same idempotency key and same payload replays the original result. Reusing the key with a different payload rejects with `IDEMPOTENCY_CONFLICT`.
- Account normal balance follows its type: assets/expenses are debit-normal; liabilities/equity/revenue are credit-normal. Account balance queries return positive values in the normal direction.

## API

`LedgerEngine.post_entry(entry)` posts or replays an immutable `JournalEntry`. `reverse_entry(entry_id, idempotency_key)` creates a separate balancing reversal. `get_account_balance(account)` and `trial_balance()` provide deterministic read-only snapshots.

The default chart contains `CASH`, `ESCROW`, `PNL_REALIZED`, `FEES`, and `EQUITY`. See [POLICY.md](POLICY.md) for boundaries and [docs/ADR-001-journal-invariants.md](docs/ADR-001-journal-invariants.md) for the architecture decision.

## Simulated P3 handoff

The CLI accepts the decision contract either flat or under `decision`:

```json
{
  "op": "p3_handoff",
  "approved": true,
  "order_id": "SIM-1002",
  "symbol": "MOCK-USD",
  "quantity": "2",
  "notional": "200",
  "reason_codes": []
}
```

All six decision fields are required. Decimal values must be strings or integers. An approved decision with an empty reason list creates a balanced mock reservation: debit `ESCROW:ORDER_RESERVE`, credit `CASH:AVAILABLE`. Rejected decisions never post. The idempotency key is deterministic per P3 `order_id` and reservation mode; replay returns the prior entry and a changed payload for that order rejects with `IDEMPOTENCY_CONFLICT`.

For a single-process replay/conflict check, pass `{"op":"p3_handoff","decisions":[decision1,decision2]}`. Both items use the same decision schema; identical items replay the same entry, while a changed payload for the same order ID fails closed.

This adapter only records mock ledger entries. It does not reserve or transfer live funds and does not import or call P3 implementation code.
