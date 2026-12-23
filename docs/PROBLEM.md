# The problem

## In one sentence

Money leaves without permission when a change quietly opens a new way to a payout, and nobody sees it, because each file still looks fine.

## Two incidents, as they were reported

Razorpay is a large Indian payments company. Its draft IPO papers, filed in December 2026, list these among the risks. I read about them [at MediaNama](https://www.medianama.com/2026/12/223-razorpay-ipo-risk-factors/) (4 December 2026, corrected on 7 December), not in the filing itself.

**A test environment, India, November 2026, ₹26 crore.** The article describes gaps in configuration and access control. A test environment could be reached from outside, and was connected to production systems. Unauthorised payouts went through.

**One merchant's account, Malaysia, October 2026, ₹50.9 crore.** Somebody got into a merchant's account at the subsidiary Curlec, and the money was diverted.

Together that is ₹76.9 crore. For scale, the company's net loss for the whole financial year 2026 was [₹391.9 crore](https://www.scommerce.com/razorpay-ipo/). According to the article, the investigations are ongoing, and the company cannot promise that the money comes back or that its insurance is enough.

## Two different failures

| | The test environment | The merchant's account |
| --- | --- | --- |
| Which way did the money take? | A way that should not exist | The normal way, used by the wrong person |
| Can a scan of code and settings see it? | Yes, this *type* of hole | No. Every check says yes |
| What Jagrith has for this type | The map, the proof and the block | The payout brake: large, new, sudden or unusual payments wait for people |

That is why Jagrith has two halves. One half alone would miss one of these types.

## Why it matters more now

- **More changes, fewer human eyes.** Razorpay's engineering blog says that [about one in three code reviews](https://razorpay.com/blog/razorpay-engineers-built-slash-slash-builds-the-rest/) that go through its AI engineer Slash are reviewed, scored, approved and merged with no human comment. These are the changes that it rates as low risk.
- **More code from AI.** The chief executive, Harshil Mathur, [said in February 2026](https://www.bwmarketingworld.com/article/when-agentic-comes-in-actions-start-happening-you-can-bring-commerce-into-it-says-razorpay-s-harshil-mathur-594231) that within one or two years no code at the company may be written directly by a human.
- **Small sums matter too.** In [another interview](https://fintechleaders.substack.com/p/harshil-mathur-razorpay-ceo-building) he explained that for many people in India a fraud of a thousand rupees can mean no food on the table the next day, and that people soon lose trust in a system that accepts fraud.

A change that is rated as low risk can still open a way to the money. One word in a settings file is a very small change. So the question "can money now leave?" should not depend on how large or how suspicious a change looks. It should be asked every time, by a machine that answers the same way every time.

## Why ordinary checks miss it

| Usual check | What it sees | What it misses |
| --- | --- | --- |
| Code review | The lines that changed | What those lines connect to, in other files |
| A scanner for single settings | "This port is open" | That behind this port is a way to a payout |
| Tests | What somebody thought of | The address that nobody thought of |
| A list of required functions | That `require_approval` is called | That it is empty, runs too late, or asks about another payment |

There are strong products that map attack paths in a cloud in general. Jagrith asks one narrow question, and tries to prove the answer in the code: does **every** way to a payout pass a login, an amount limit and an approval of **this** payment? In a short search I found nothing that does exactly this. A short search can miss things.

## What I do not claim

- **That Jagrith would have stopped either incident.** The exact causes are not public.
- **That AI-written code caused them.** I found nothing that says so.
- **That it has run at a real company.** It has not. It was tried on made-up systems, and on public projects by other people, which it only read.
- **Any connection to Razorpay.** This is independent work. No system of any payment company was contacted, scanned or tested.

## What I built instead of a claim

- **A made-up payments company** that you can start on your own computer. In the safe version a fake attack moves nothing. Change one setting, and the same attack moves fake money. Jagrith blocks that change.
- **124 labelled changes**, half safe and half unsafe, with every miss published: [RESULTS.md](RESULTS.md).
- **A real pull request**, [blocked by GitHub itself](https://github.com/sujanhu5/Jagrith/pull/1) at the line that opens the hole.
- **A site where you can try to prove me wrong**: <https://jagrith.sujanhu96.workers.dev/check>.
