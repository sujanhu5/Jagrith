# Report: version 2

Run it from this folder, then open <http://127.0.0.1:8787>:

```powershell
.\.venv\Scripts\python -m moneypath_api.app
```

## Check these first

1. **Live demo, Kubernetes.** Scan "Point the partner sandbox at live payouts" alone, then "Let the partner team connect to payouts" alone. Both are SAFE. Scan them together: UNSAFE.
2. **Live demo, "Send the money to a different field".** The approval runs but is about somebody else.
3. **Permits.** Seven ways to cheat, all refused with real signatures.
4. **Results.** The first runs are the numbers to trust.

## Honest numbers

- Version 2, first run on 24 new cases: 8 of 12 unsafe changes caught, 0 of 12 safe changes wrongly blocked. A simple checker: 4 and 2.
- After fixing one bug those cases revealed: 11 of 12. No longer a clean test.
- All cases are made up and written by the same builder as the engine.

## What is still not real

- It has not been tried on a real company's code or a real cluster.
- The GitHub workflow has not run on GitHub. The Dockerfiles have not been built.
- The PayNest companies do not use permits yet. The permit page shows them on their own.
- The website has no login. It is for this computer only.
- Approver keys are made fresh for each demo. A real system needs a safe place for them.

## Where things are

- Version 1: `git switch v1-saved`. Version 2: `git switch v2`. Nothing was pushed.
- No licence was added. That is your choice.
