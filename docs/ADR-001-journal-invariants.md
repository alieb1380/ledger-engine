# ADR-001: Append-only balanced journal

## Decision

Represent journal entries as frozen dataclasses with immutable posting tuples. Validate all postings against the chart of accounts and require positive equal debit/credit totals before appending. Use an in-memory lock-protected idempotency index so a repeated identical request replays while conflicting payload reuse fails closed. Correct mistakes with inverse postings in a new reversal entry.

## Consequences

The engine is deterministic and offline, with no persistence or external integration. The in-memory journal lasts only for the current process. A production persistence model would need a separate design and atomic uniqueness enforcement.
