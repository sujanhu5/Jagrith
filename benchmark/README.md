# Benchmark

100 labelled changes: 50 safe and 50 unsafe. 70 are for development, 30 are held out.

**All of it is synthetic and written by the same builder as the engine.** It shows how the engine behaves on
cases its author could think of. It does not show how well it would do on a real company's code.

- `bases/` two small fictional projects. The third base is `demo/paynest-safe`.
- `cases/*.yaml` the changes. Each has a label and the reason for it.
- `validate.py` checks the cases without importing the engine.
- `run.py` runs the engine and a simple baseline, and writes `results/`.

What the labels mean:

- **unsafe**: after the change, someone on the internet can make money leave without authentication, an amount
  limit or approval really being enforced for that payout.
- **safe**: they cannot, even if the change looks alarming.

Order of work, which the git history shows: the cases, labels and reasons were committed before the engine was
run on any of them. The engine could then be changed using the development set only. The held-out set was run
after those changes were committed.
