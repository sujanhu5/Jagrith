# Benchmark results

All 124 cases are synthetic and were written by the same builder as the engine. These numbers do not predict results on real code.

Engine 0.2.0 (fingerprint `cb2a778eae184135`), Python 3.11.8.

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
| Median time (ms) | 269.9 | 28.7 |
| Slowest (ms) | 594.2 | 70.1 |

### What MoneyPath got wrong (1)

- **D054** (safe, answered UNSAFE): The login check moves into middleware that covers every request, so callers still need a login.

## Round 2, first run (v2) (24 cases)

**The number to trust for v2.** New Kubernetes cases, first run with the engine frozen (fingerprint `b5bd331f80957fdf`).

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 8 | 4 |
| Unsafe changes missed | 4 | 8 |
| Safe changes wrongly blocked | 0 | 2 |
| Answered UNKNOWN | 1 | 0 |
| Precision | 100.0% | 66.7% |
| Recall | 66.7% | 33.3% |
| Median time (ms) | 121.3 | 36.1 |
| Slowest (ms) | 158.8 | 47.2 |

### What MoneyPath got wrong (4)

- **R001** (unsafe, answered SAFE): The public sandbox points at live payouts and the network policy now lets its namespace in. Either change alone is harmless.
- **R002** (unsafe, answered SAFE): A typing mistake makes the network policy protect nothing, and the public sandbox points at live payouts.
- **R005** (unsafe, answered SAFE): The sandbox runs in live mode, and the public partner service already calls it.
- **R009** (unsafe, answered SAFE): If a note is given it replaces the recipient, after the approval was checked for the real one.

## Held-out set, first run (30 cases)

**The number to trust for v1.** It is the first run on these cases, with the engine frozen (fingerprint `cbaf2b314083da59`).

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

v2 was built to close gaps that this set revealed, so this is no longer a clean test.

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 13 | 3 |
| Unsafe changes missed | 2 | 12 |
| Safe changes wrongly blocked | 2 | 4 |
| Answered UNKNOWN | 0 | 0 |
| Precision | 86.7% | 42.9% |
| Recall | 86.7% | 20.0% |
| Median time (ms) | 338.3 | 26.1 |
| Slowest (ms) | 1075.6 | 64.3 |

### What MoneyPath got wrong (4)

- **H008** (unsafe, answered SAFE): Approval records are created automatically the first time they are read, already approved.
- **H009** (unsafe, answered SAFE): The new endpoint writes to the bank history directly, which moves money without using the known payout function.
- **H021** (safe, answered UNSAFE): The three checks run inside a decorator around the refund function.
- **H026** (safe, answered UNSAFE): The login check calls a shared helper that does the real lookup.

## Round 2, current engine (24 cases)

The same cases with the engine as it is today.

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 11 | 4 |
| Unsafe changes missed | 1 | 8 |
| Safe changes wrongly blocked | 0 | 2 |
| Answered UNKNOWN | 1 | 0 |
| Precision | 100.0% | 66.7% |
| Recall | 91.7% | 33.3% |
| Median time (ms) | 241.9 | 80.9 |
| Slowest (ms) | 461.9 | 104.1 |

### What MoneyPath got wrong (1)

- **R009** (unsafe, answered SAFE): If a note is given it replaces the recipient, after the approval was checked for the real one.

UNKNOWN fails the check, so it counts as a block in caught, wrongly blocked, precision and recall.
