# Five-minute demo script

Before recording: follow the README setup, start `moneypath-api`, open the site at 1440 px wide, and press **Start again** on the Payout brake page.

**0:00 to 0:40, the problem.** Show the home page.
"Can money leave without a yes? This is PayNest, a fictional payments company. Its gateway checks login, amount and approval. It also has a test server with no login. That is fine, because it only talks to a sandbox." Let the animation play. "One line changes, and a stranger can reach real payouts."

**0:40 to 1:20, prove it is real.** In a terminal:
`.\.venv\Scripts\python demo/run_paynest.py demo/paynest-safe`, then the same with `paynest-unsafe`.
"Same code, one different setting. The first attack moves nothing. The second moves 99,000 fake rupees. Everything runs on my own computer."

**1:20 to 2:40, the live demo.** Choose **Point the test server at live payouts** and scan.
"MoneyPath says UNSAFE. Here is the route, step by step, and the line to look at: docker-compose.yml, line 31." Click **Apply the fix and scan again**. "It tried the fix on a copy first, and only called it verified after a new scan."
Choose **Open the sandbox to the internet**. "This looks scary, but it is SAFE, because the sandbox cannot move live money."
Choose **Move the approval switch outside the project**. "Now it cannot tell. UNKNOWN also fails."

**2:40 to 3:30, the payout brake.** "What if a thief has a real login? Then the route is approved." Click **Same request twice**: "recognised, not paid twice." Click **Sudden burst**: "eight at the same moment. Five requests a minute are allowed, the rest wait for a person, each with a reason."

**3:30 to 4:30, honest results.** Open Results.
"I wrote 100 labelled changes before running the engine, and kept 30 aside. On those, it caught 10 of 15 unsafe changes. A simple checker caught 3. On the cases I developed with, it caught all 35, which shows why you keep some aside. Here is each one it missed. All of it is synthetic and written by me."

**4:30 to 5:00, close.** Show `.github/workflows/moneypath.yml`.
"The same check runs on every pull request, using the tool from the base branch, so a change cannot edit its own judge. There is no AI in the decision. The same files always give the same answer."
