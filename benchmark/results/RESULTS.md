# Benchmark results

All 100 cases are synthetic and were written by the same builder as the engine. These numbers do not predict results on real code.

Engine 0.1.0 (fingerprint `cbaf2b314083da59`), Python 3.11.8.

## Development set (70 cases)

| | MoneyPath | Simple baseline |
| --- | --- | --- |
| Unsafe changes caught | 35 | 12 |
| Unsafe changes missed | 0 | 23 |
| Safe changes wrongly blocked | 1 | 6 |
| Answered UNKNOWN | 1 | 0 |
| Precision | 97.2% | 66.7% |
| Recall | 100.0% | 34.3% |
| Median time (ms) | 78.9 | 6.9 |
| Slowest (ms) | 112.3 | 13.1 |

### What MoneyPath got wrong (1)

- **D054** (safe, answered UNSAFE): The login check moves into middleware that covers every request, so callers still need a login.

## Held-out set (30 cases)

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

UNKNOWN fails the check, so it counts as a block in caught, wrongly blocked, precision and recall.
