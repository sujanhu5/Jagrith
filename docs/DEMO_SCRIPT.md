# Five-minute demo

Everything here runs on the [live site](https://jagrith.sujanhu96.workers.dev). Before you start, open the check page once, so that Python has loaded, and keep a phone ready.

**0:00 to 0:40, the problem.** Home page.
"Money rarely leaves because one line is obviously wrong. It leaves because two harmless things connect. Reports about Razorpay's draft IPO papers describe a test environment that could be reached from outside and was connected to production: ₹26 crore. I do not claim that I would have stopped it. I built a check for that type of failure."

**0:40 to 1:40, one word.** Check a project, **A test server that pays for real**.
"Nobody needs a login here, which is fine for a sandbox. But one word points at the real payments." It says UNSAFE. Click **Point it at the sandbox again**: SAFE.
Then **Wallet with all three checks**: SAFE. Click **Approve ₹1, pay the full amount**. "The approval still runs and still says yes. But it was asked about one rupee. UNSAFE."

**1:40 to 2:20, where it belongs.** Open [pull request 1](https://github.com/sujanhu5/Jagrith/pull/1) on GitHub.
"Seven friendly lines, for faster refunds. GitHub blocked it, at line 68. No AI decides this. The same files always give the same answer." Then show the same pull request on the site, under **A pull request**.

**2:20 to 3:10, the AI agent.** AI agents, checks off. Pick a trick.
"Mitra can send refunds, and she reads what strangers write." The real model often refuses, so say so, and switch to the practice agent, which is easy to trick. Turn the checks on and send the same trick. "The checks never read the chat, so nobody can talk them round."

**3:10 to 4:10, the last defence.** Payout brake, open a room, and open the link on the phone.
Send **A thief in a hurry**. "The login is real, so no scan can see this. Too many in one minute, so it waits." Decide on the phone, and let people watch the laptop change.

**4:10 to 5:00, the honest part.** Outside code.
"On my own unseen cases it caught 18 of 27 at the first try, and a simple checker 7. On code by other people the first try found 2 of 26 ways to the money. I fixed the causes and tried three new projects: 7 of 7. Some parts are still weak, and the site says which ones. What I need next is other developers who prove me wrong."

## If the internet is down

Start `moneypath-api` from the project folder and open <http://127.0.0.1:8787>. Everything works except live rooms, live pull requests and the hosted AI model.

To show the attack itself, with fake money on your own computer:

```powershell
.\.venv\Scripts\python demo/run_paynest.py demo/paynest-safe
.\.venv\Scripts\python demo/run_paynest.py demo/paynest-unsafe
```

The two versions differ in one setting. The first attack moves nothing, and the second moves 99,000 fake rupees.
