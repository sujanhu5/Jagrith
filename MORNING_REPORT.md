# Report: ready to show

Start it from this folder, then open <http://127.0.0.1:8787>:

```powershell
.\.venv\Scripts\python -m moneypath_api.app
```

It works without internet.

## New: check any FastAPI project

Open **Check my code** and give it a folder, a ZIP or a public GitHub link. It finds the money functions by itself, shows the open addresses, and writes fixes. Try a fix on a copy of the project first.

**A pull request** on the same page shows what people would see on GitHub. The README has the eight lines that switch it on.

**Approvals** is the other half: fixed apps ask there before money moves. The first time, enter your name and choose a PIN.

## Say this in one breath

"MoneyPath checks each code or settings change and asks: can money now leave without the required approval? If yes, it blocks the change and shows the exact route."

## Show these, in this order (about five minutes)

1. **Home.** One harmless-looking line opens a route to real payouts.
2. **Live demo, Kubernetes.** Scan "Point the partner sandbox at live payouts" alone: SAFE. Scan "Let the partner team connect to payouts" alone: SAFE. Scan both: UNSAFE. This is the best moment.
3. **Permits.** Click "Raise the amount after approval". The signature refuses it.
4. **Outside code.** First try on other people's code: 2 of 26. After fixing, on three new projects: 7 of 7. On five Flask projects with no setup: 7 of 8 at the first try.

The full script is in docs/DEMO_SCRIPT.md, and likely questions are in docs/INTERVIEW_GUIDE.md.

## Do not claim

- That it has run at a real company. It has not.
- That 7 of 7 means it is finished. It is three small projects.
- That it would have stopped any real company's incident.
- The names of the outside projects, or their weak spots.

## What is still not real

- The GitHub workflow has not run on GitHub. The Dockerfiles have not been built.
- The website has no login. It is for this computer only.
- Approver keys are made fresh for each demo. A real system needs a safe place for them.

## Where things are

- The newest version is on `main`. Version 1: `git switch v1-saved`.
- The outside projects are in `external/`, which Git ignores. Delete that folder any time. The app does not need it.
- The licence is MIT. See LICENSE.
