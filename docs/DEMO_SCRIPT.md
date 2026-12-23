# Five-minute demo script

Before recording: follow the README setup, start `moneypath-api`, open the site at 1440 px wide, and press **Start again** on the Payout brake page.

**0:00 to 0:40, the problem.** Show the home page.
"Can money leave without a yes? This is PayNest, a fictional payments company. Its gateway checks login, amount and approval. It also has a test server with no login. That is fine, because it only talks to a sandbox." Let the animation play. "One line changes, and a stranger can reach real payouts."

**Or start with real code.** Open **Check my code** and give it a project folder. Point at the address with three red words, the marked line, and then **Write the fixes**. For proof, run the downloaded tests on a copy: they fail before the fix and pass after it. Try this on the project before you present it.

**0:40 to 1:20, prove it is real.** In a terminal:
`.\.venv\Scripts\python demo/run_paynest.py demo/paynest-safe`, then the same with `paynest-unsafe`.
"Same code, one different setting. The first attack moves nothing. The second moves 99,000 fake rupees. Everything runs on my own computer."

**1:20 to 2:40, the live demo.** Open Live demo, on **Kubernetes**.
Scan **Point the partner sandbox at live payouts** alone. "SAFE. The network policy keeps it out." Untick it and scan **Let the partner team connect to payouts** alone. "Also SAFE. Two different people could approve these on two different days." Tick both and scan. "Together: UNSAFE. Here is the route, and the line to look at." Click **Apply the fix and scan again**.
Then scan **Send the money to a different field** alone. "The approval check still runs and still says yes, but about somebody else. MoneyPath notices that too."

**2:40 to 3:30, approvals.** Open Approvals. Send **Everyday payment**: paid at once. Send **Somebody new**: it stops and says why. Approve it with your PIN and send it again. "This shop uses the same file that a fix adds. Ordinary payments pass, unusual ones wait for a person." If there is time, open **Try to cheat a signed yes**. Click **Raise the amount after approval**, **Edit the permit itself** and **Use the same approval twice**. "An approval is signed for one exact payout. Change anything, or use it again, and it is refused. These are real signatures, made just now." 

**3:30 to 4:40, honest results.** Open Results.
"Labels were written before the engine ran on the cases. On 24 new Kubernetes cases, the first run caught 8 of 12 unsafe changes and blocked nothing by mistake. A simple checker caught 4. Three of my misses were one bug, which I fixed, but I still show the first number. All of it is synthetic and written by me."

Then open **Outside code**. "Then I tried it on projects other people wrote. The first try found 2 of 26 ways to the money, and called one unsafe project safe. I fixed the causes, froze the tool, and tried three projects it had never seen: 7 of 7. It is a small test, but it is the most honest one I have."

**4:40 to 5:00, close.** Open **Check my code**, then **A pull request**, and click **A change that opens a hole**.
"Eight lines in a repository, and this runs on every pull request. It blocks the change and marks the line. There is no AI in the decision. The same files always give the same answer."
