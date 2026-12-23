# Questions and answers

Every main part in simple words, and honest answers to the questions that people ask. The problem itself is in [PROBLEM.md](PROBLEM.md).

## The parts

**The idea.** Think of a train map. The internet is the first station and "money leaves" is the last. A ticket needs three stamps: login, amount limit, approval. Jagrith looks for any line that reaches the last station with a stamp missing.

**PayNest.** A pretend payments company with a gateway, dashboard, test server, payout service, approval service and ledger. The safe and unsafe versions differ by one setting. A script starts it on your computer and tries the attack with fake money.

**Reading files.** Docker Compose and Terraform say which services exist, who can talk to whom, and what settings they get. Python's `ast` module turns code into a tree, so Jagrith can study it without running it.

**The graph.** Dots and arrows. Dots are the internet, services, keys, endpoints and payouts. Arrows mean "can reach" or "can use", and each remembers its file and line.

**Checking guards.** The policy file says "this function checks approval". Jagrith does not believe it. It reads the function and asks: can it say no, every time, for the right reason?

**Approval binding.** A check can say yes about the wrong thing. Jagrith gives each value a name such as "the recipient in the request", then sees if the approved name and the paid name are the same.

**Permits.** A signed yes for one exact payout, like a cheque with the name and amount filled in. Change anything and the signature no longer fits.

**The search.** It walks outward from the internet, nearest places first (breadth-first search). It remembers the place *and* the stamps collected so far.

**SAFE, UNSAFE, UNKNOWN.** UNKNOWN means "I cannot tell". It fails the check, because guessing with money is a bad idea.

**Diff.** Compares two versions and says which bad routes the change created and which were already there.

**The fix.** It undoes the smallest part of the change on a copy, scans again, and only then says "verified".

**The payout brake.** For stolen logins. Four written rules decide allow or pause. On the hosted site a room shows paused payouts on every device at once, and people answer together.

**The editor.** Nine small projects, or your own code. Every change is checked again, so you can see which single word opens the way.

**Idempotency.** Each request has a unique key. If the same key comes twice, for example after a network problem, the first answer is returned and nobody is paid twice.

**The benchmark.** 124 labelled changes. 70 to learn from, 30 kept aside for version 1, and 24 new ones for version 2.

**The GitHub check.** Runs the comparison on each pull request with read-only access.

## What is new here

**Why this problem?** Razorpay's draft IPO papers, as reported, describe ₹26 crore lost through a test environment that was connected to production, and ₹50.9 crore through one merchant's account. I wanted to know if a machine could notice that type of failure before it happens.

**Would it have prevented those?** I do not know, and I do not claim it. The exact causes are not public.

**Did AI build this?** An AI coding agent, Claude Code, wrote it together with me. The decisions, tests and failures are written down, and no AI takes part in the answers that Jagrith gives.

**What is different from other tools?** Most tools ask "is there a check?". Jagrith also asks "was the check about the payment that is sent?", and it joins changes that are only dangerous together.

**Why sign approvals?** A row in a database that says "approved" can be reused or edited by anyone who reaches it. A signature covers the exact payout, and the payout service cannot make one, because it has only public keys.

**What did testing on new cases teach you?** The first run caught 8 of 12. Three misses had one cause: Kubernetes secrets are copied between namespaces, and I treated the copies as different keys. I fixed it and still report 8.

**What happened on code you did not write?** The first try found 2 of 26 ways to the money and called one unsafe project SAFE. My made-up cases all shared my own coding habits. I fixed the causes, froze the tool and tried three new projects: 7 of 7 ways found, 6 of 7 logins read correctly. The tool also no longer says SAFE when it finds no route to the money at all, because that usually means it did not understand the code.

**What was hard about Flask?** FastAPI checks raise an error, and Flask checks answer "401" from inside a decorator. I rewrite a decorator, only for reading, into a plain function that raises when it refuses. Then the same rules judge both. It also finds a login written above the route, which looks right and never runs.

**How do you know a hole is real, and that the fix works?** Jagrith writes a test for each one. It sends the attack and then an honest request. Before the fix the attack reaches the payout function, so the test fails. After the fix only the honest request gets through. If neither does, the test says it cannot tell. These tests also found a bug in my own fixes that the scan had missed.

## 20 questions and answers

1. **What does Jagrith do, in one sentence?**
   It checks whether a change lets money leave without login, an amount limit and approval, and shows the exact route.

2. **Why not just check each setting?**
   The danger is in how settings connect. My simple checker does exactly that. On first runs it caught 7 of 27 unseen unsafe changes, and Jagrith caught 18.

3. **Why remember guards as well as places in the search?**
   Two routes can meet at one service, one approved and one not. If I only marked places as visited, the approved route could hide the unapproved one.

4. **Can the search run forever if services call each other?**
   No. There is a limited number of places and of guard combinations, and each pair is visited once.

5. **How do you know a guard is real?**
   Every normal way out of the function must come after a test that compares the request with something trusted. An empty function, a swallowed error or a debug shortcut fails this.

6. **What if you cannot read the guard's code?**
   The result is UNKNOWN, which fails.

7. **Why is a service key not a login?**
   It proves which service is calling, not which person. If the open test server holds the key, a stranger can use it through that server. So a key only opens doors.

8. **Why no AI in the decision?**
   A security check must give the same answer each time and be able to explain it. AI can optionally reword the explanation. It gets a copy, so it cannot change the result.

9. **Could a developer edit moneypath.yaml to get past the check?**
   The comparison uses the lower of the two amount limits and every payout named in either version. Removing a guard from the list makes it count for less, not more.

10. **What does AST mean?**
    Abstract syntax tree: code turned into a tree of parts such as "if", "compare" and "call". I can study it without running unknown code.

11. **Tell me about a bug you found.**
    Two helper functions called each other, and the payout was in a branch that the first call's numbers ruled out. The engine said SAFE. Now, when a function calls itself again, it is walked once more with unknown arguments.

12. **Why does development show 100% recall and first runs only about 67%?**
    I improved the engine using the development cases, so it fits them. The held-out number is closer to how it handles something new. That is the point of holding cases back.

13. **What are precision and recall?**
    Precision: when it blocks, how often is it right? Recall: of all unsafe changes, how many did it catch? UNKNOWN counts as a block.

14. **What does it miss?**
    For example, `note or recipient`: the engine sees that the link is not proven and warns, but does not block unless strict mode is on. It also misses payout code that the policy file does not name.

15. **Is the benchmark fair?**
    Partly. Labels came first and 54 cases were kept away from development. But I wrote both the cases and the engine, and all are small and made up. It does not predict results on real code. That is why I also tried twenty projects written by others.

16. **Why store money as whole paise?**
    Computers store many decimals only approximately, so 0.1 + 0.2 is not exactly 0.3. Whole numbers do not lose money.

17. **How does the brake handle many requests at once?**
    Each request takes the database write lock before it reads the totals. They are judged one after another, so ten requests cannot all see the same old total. A test sends 30 at once.

18. **Why pause instead of block?**
    A large or new payout is often real. A person decides, and it cannot be the person who asked for it.

19. **How is the GitHub check kept safe?**
    It uses the tool from the base branch, reads the pull request as text, has no secrets and can only read. Actions are pinned to exact versions.

20. **What would you do next?**
    Have other developers judge it on their own code. Then confirm logins in middleware, read Helm charts, and improve the check for spending from somebody else's account, which still finds only 1 of 6 real cases.
