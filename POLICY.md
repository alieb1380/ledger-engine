# Ledger policy

This library is a local simulation. It never submits orders, connects to a broker/exchange, or loads credentials.

- Monetary values accept finite decimal strings, integers, or `Decimal`; JSON/Python floats, booleans, nulls, NaN, and infinity are invalid.
- A posting must target a known account and carry exactly one positive debit or credit (or a nonzero signed delta, positive meaning debit).
- An entry must have at least one posting and total debits equal total credits, both greater than zero.
- Journal entries cannot be edited or deleted. Reversals append equal-and-opposite postings and reference the original entry.
- Idempotency replay requires the same normalized full entry payload. A conflicting reuse rejects with `IDEMPOTENCY_CONFLICT`.
- `trial_balance()` verifies total journal debits equal total journal credits.
- The P3 adapter accepts only the approved JSON decision contract and posts simulated reservation entries to the in-memory ledger. It does not handle live funds.
- Invalid input and unexpected failures do not mutate the journal.
