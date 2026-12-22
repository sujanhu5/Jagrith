# Morning report

MoneyPath is built and working on your computer. Nothing was pushed, deployed or published.

## Run it

In PowerShell, from this folder (everything is already installed and built):

```powershell
.\.venv\Scripts\moneypath-api
```

Open <http://127.0.0.1:8787>.

## Check these first

1. **Live demo page.** Choose "Point the test server at live payouts", scan, then apply the fix. You should see UNSAFE, then SAFE.
2. **Results page.** Read the misses. This is the part people will ask you about.
3. **The fake attack:** `.\.venv\Scripts\python demo/run_paynest.py demo/paynest-unsafe` should say `"attack_worked": true`. With `paynest-safe` it should say `false`.
4. **docs/INTERVIEW_GUIDE.md**, before you show this to anyone.

## What works

- Safe demo passes, unsafe demo is blocked at `docker-compose.yml:31`, and the suggested fix passes a new scan.
- All 187 Python tests and 29 website tests pass, with none skipped.
- The website was opened in Microsoft Edge: all five pages at 375, 768 and 1440 px. There were no console errors, no cut-off content, and no problems from an automated accessibility check (axe, WCAG 2 A and AA). Animation, reduced motion and the keyboard menu were tried too.
- The README steps were followed in a fresh copy of the project on this computer. The benchmark gave the same answers there.

## Benchmark, honestly

- **Held-out first run: 10 of 15 unsafe changes caught, 2 of 15 safe changes wrongly blocked.** Use this number.
- Development: 35 of 35 caught, 1 of 35 wrongly blocked. The engine was improved on these cases.
- Held-out today: 11 of 15. I improved the engine after the first run with a general check for hidden payouts, which overlaps with some held-out cases. So this is no longer a clean test, and it is labelled that way everywhere.
- All cases are made up, and written by the same builder as the engine.

## What does not work, or was not tested

- **The GitHub workflow has not run on GitHub**, because nothing was pushed. Its settings and its main script were tested here.
- **Docker was not used.** The PayNest Dockerfiles have not been built.
- The clean install was a fresh copy on this same Windows computer, not a new machine. Linux and macOS were not tried.
- Screen readers and real phones were not tried.
- Known misses and false blocks are listed in docs/THREAT_MODEL.md. The main one: MoneyPath sees that an approval check runs, not which payout the approval is for.
- One harmless warning appears in the API tests, from FastAPI's own test tool.

## Your decisions

- **Licence:** none was added. Without one, others may not reuse the code.
- **Commit details:** commits use the name and email from your Git settings. Check them with `git log -1` before you push.
