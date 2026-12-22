# Interview guide

Simple explanations of every main part, then 20 likely questions.

## The parts

**The idea.** Think of a train map. The internet is the first station and "money leaves" is the last. A ticket needs three stamps: login, amount limit, approval. MoneyPath looks for any line that reaches the last station with a stamp missing.

**PayNest.** A pretend payments company with a gateway, dashboard, test server, payout service, approval service and ledger. The safe and unsafe versions differ by one setting. A script starts it on your computer and tries the attack with fake money.

**Reading files.** Docker Compose and Terraform say which services exist, who can talk to whom, and what settings they get. Python's `ast` module turns code into a tree, so MoneyPath can study it without running it.

**The graph.** Dots and arrows. Dots are the internet, services, keys, endpoints and payouts. Arrows mean "can reach" or "can use", and each remembers its file and line.

**Checking guards.** The policy file says "this function checks approval". MoneyPath does not believe it. It reads the function and asks: can it say no, every time, for the right reason?

**The search.** It walks outward from the internet, nearest places first (breadth-first search). It remembers the place *and* the stamps collected so far.

**SAFE, UNSAFE, UNKNOWN.** UNKNOWN means "I cannot tell". It fails the check, because guessing with money is a bad idea.

**Diff.** Compares two versions and says which bad routes the change created and which were already there.

**The fix.** It undoes the smallest part of the change on a copy, scans again, and only then says "verified".

**The payout brake.** For stolen logins. Four fixed rules decide allow or pause. A person reviews paused payouts.

**Idempotency.** Each request has a unique key. If the same key comes twice, for example after a network problem, the first answer is returned and nobody is paid twice.

**The benchmark.** 100 labelled changes. 70 to learn from, 30 hidden until the engine was frozen.

**The GitHub check.** Runs the comparison on each pull request with read-only access.

## 20 questions and answers

1. **What does MoneyPath do, in one sentence?**
   It checks whether a change lets money leave without login, an amount limit and approval, and shows the exact route.

2. **Why not just check each setting?**
   The danger is in how settings connect. My simple checker does exactly that and caught 3 of 15 held-out unsafe changes. MoneyPath caught 10.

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

12. **Why does development show 100% recall and held-out only 66.7%?**
    I improved the engine using the development cases, so it fits them. The held-out number is closer to how it handles something new. That is the point of holding cases back.

13. **What are precision and recall?**
    Precision: when it blocks, how often is it right? Recall: of all unsafe changes, how many did it catch? UNKNOWN counts as a block.

14. **What does it miss?**
    For example, an approval that is checked for one payout while another is sent. It sees that the check ran, not what it was about.

15. **Is the benchmark fair?**
    Partly. Labels came first and 30 cases were held back. But I wrote both the cases and the engine, and all are small and made up. It does not predict results on real code.

16. **Why store money as whole paise?**
    Computers store many decimals only approximately, so 0.1 + 0.2 is not exactly 0.3. Whole numbers do not lose money.

17. **How does the brake handle many requests at once?**
    Each request takes the database write lock before it reads the totals. They are judged one after another, so ten requests cannot all see the same old total. A test sends 30 at once.

18. **Why pause instead of block?**
    A large or new payout is often real. A person decides, and it cannot be the person who asked for it.

19. **How is the GitHub check kept safe?**
    It uses the tool from the base branch, reads the pull request as text, has no secrets and can only read. Actions are pinned to exact versions.

20. **What would you do next?**
    Follow which payout an approval is about, confirm middleware logins, read more kinds of config, and test on real open-source projects with labels written by someone else.
