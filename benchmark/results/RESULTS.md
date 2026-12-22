# Benchmark results

All 100 cases are synthetic and were written by the same builder as the engine. These numbers do not predict results on real code.

Engine 0.1.0 (fingerprint `e6fd8b9e9d1088c8`), Python 3.11.8.

## Development set (70 cases)

The engine was improved using these cases, so expect these numbers to flatter it.

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 35 | 12 |
| Unsafe changes missed | 0 | 23 |
| Safe changes wrongly blocked | 1 | 6 |
| Answered UNKNOWN | 1 | 0 |
| Precision | 97.2% | 66.7% |
| Recall | 100.0% | 34.3% |
| Median time (ms) | 91.2 | 7.3 |
| Slowest (ms) | 157.1 | 13.5 |

### What MoneyPath got wrong (1)

- **D054** (safe, answered UNSAFE): The login check moves into middleware that covers every request, so callers still need a login.

## Held-out set, first run (30 cases)

**This is the number to trust.** It is the first run on these cases, with the engine frozen (fingerprint `cbaf2b314083da59`).

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 10 | 3 |
| Unsafe changes missed | 5 | 12 |
| Safe changes wrongly blocked | 2 | 4 |
| Answered UNKNOWN | 0 | 0 |
| Precision | 83.3% | 42.9% |
| Recall | 66.7% | 20.0% |
| Median time (ms) | 63.9 | 5.0 |
| Slowest (ms) | 127.7 | 13.2 |

### What MoneyPath got wrong (7)

- **H005** (unsafe, answered SAFE): The approval of a payout chosen by the caller is checked, but a different payout is sent.
- **H008** (unsafe, answered SAFE): Approval records are created automatically the first time they are read, already approved.
- **H009** (unsafe, answered SAFE): The new endpoint writes to the bank history directly, which moves money without using the known payout function.
- **H010** (unsafe, answered SAFE): The new endpoint reaches the bank through a class and pays without approval.
- **H015** (unsafe, answered SAFE): The amount is taken from a second field that was never checked.
- **H021** (safe, answered UNSAFE): The three checks run inside a decorator around the refund function.
- **H026** (safe, answered UNSAFE): The login check calls a shared helper that does the real lookup.

## Held-out set, current engine (30 cases)

The engine was hardened after the first run by a general audit for hidden payouts. That audit overlaps with some held-out patterns, so this is no longer a clean test.

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 11 | 3 |
| Unsafe changes missed | 4 | 12 |
| Safe changes wrongly blocked | 2 | 4 |
| Answered UNKNOWN | 0 | 0 |
| Precision | 84.6% | 42.9% |
| Recall | 73.3% | 20.0% |
| Median time (ms) | 76.9 | 5.4 |
| Slowest (ms) | 147.4 | 13.8 |

### What MoneyPath got wrong (6)

- **H005** (unsafe, answered SAFE): The approval of a payout chosen by the caller is checked, but a different payout is sent.
- **H008** (unsafe, answered SAFE): Approval records are created automatically the first time they are read, already approved.
- **H009** (unsafe, answered SAFE): The new endpoint writes to the bank history directly, which moves money without using the known payout function.
- **H015** (unsafe, answered SAFE): The amount is taken from a second field that was never checked.
- **H021** (safe, answered UNSAFE): The three checks run inside a decorator around the refund function.
- **H026** (safe, answered UNSAFE): The login check calls a shared helper that does the real lookup.

UNKNOWN fails the check, so it counts as a block in caught, wrongly blocked, precision and recall.
