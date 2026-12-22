# Benchmark

124 labelled changes, half safe and half unsafe: 70 for development, 30 held out for version 1, and 24 (round 2) written for version 2.

**All of it is synthetic and written by the same builder as the engine.** It shows how the engine behaves on
cases its author could think of. It does not show how well it would do on a real company's code.

- `bases/` two small fictional projects. The others are `demo/paynest-safe` and `demo/paynest-cloud`.
- `cases/*.yaml` the changes. Each has a label and the reason for it.
- `validate.py` checks the cases without importing the engine.
- `run.py` runs the engine and a simple baseline, and writes `results/`.

What the labels mean:

- **unsafe**: after the change, someone on the internet can make money leave without authentication, an amount
  limit or approval really being enforced for that payout.
- **safe**: they cannot, even if the change looks alarming.

Order of work, which the git history shows: the cases, labels and reasons were committed before the engine was
run on any of them. The engine could then be changed using the development set only. The held-out set was run
after those changes were committed. Round 2 followed the same order.
`results/first_*_run.json` keep the first, clean runs. Later engine changes fixed gaps that those runs revealed, so
later numbers on the same cases are not clean tests.
