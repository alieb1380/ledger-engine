# Agent operating rules

- This project is offline and simulation-only. Never add broker/exchange connections or secrets.
- Parse monetary values into `Decimal`; reject floats and non-finite values.
- Preserve append-only journal behavior. Correct entries only with explicit reversals.
- Enforce balanced entries and idempotency conflicts fail-closed.
- Run `python -m pytest -v` after changes.
