# Decisions

Each entry: what was chosen, and why.

1. **Two full copies of PayNest** (`demo/paynest-safe`, `demo/paynest-unsafe`) so `moneypath diff BEFORE AFTER` works on plain folders. A test proves they differ by exactly one setting.
2. **PayNest runs as local Python processes**, using the real Compose settings with host names rewritten to 127.0.0.1. Docker is not needed. The runner refuses any other host.
3. **moneypath.yaml names candidates, code confirms them.** It lists payout functions and functions that claim to be guards. A claim counts only if the code can refuse on every path for the right reason. A provably empty guard is "missing"; one whose source cannot be read is UNKNOWN.
4. **Service keys are a fourth, helper guard type.** A shared key proves which *service* is calling, not which person, so it never counts as authentication. It closes a door only for callers that do not hold the key.
5. **All three guards are always required.** The policy cannot switch one off.
6. **A change cannot loosen its own rules.** `diff` uses the lower of the two amount limits and every payout either version names.
7. **The exit code follows the new version as a whole**, so an old unsafe route also fails the check. New and existing routes are listed separately.
8. **Own small Terraform reader** for a documented subset, to keep line numbers and avoid a dependency. Unsupported public entry points give UNKNOWN.
9. **Fixes are reverts of single edited spots** (nearest to the blamed line first), or closing a public port when there is no earlier version. "Verified" means a new scan of a temporary copy was SAFE.
10. **MIT licence**, added when the owner asked for one before publishing.
11. **The live demo offers a fixed list of changes** and never accepts a file path, so the web API cannot be used to read other folders.
12. **Brake limits** are fixed numbers in `brake.py`: large from Rs 25,000, new recipient from Rs 5,000, 5 requests a minute, Rs 1,00,000 a day. Small test payments do not make a recipient trusted.
13. **The demo API has no login.** It listens on 127.0.0.1 only and checks the host name. Reviewer names are typed in, not proven.
14. **The first held-out run is the headline number.** It was made once, on a frozen engine, right after the labels and development fixes were committed. A general audit for hidden payouts came afterwards. It overlaps with some held-out patterns, so the later held-out number is shown but marked as no longer clean. The remaining held-out failures were left unfixed on purpose.
15. **UNKNOWN counts as a block** in precision and recall, because it fails the check. It is also counted on its own.
16. **Middleware and decorator guards are not trusted.** Guessing that some middleware is a login check could give a false SAFE. Such projects are blocked wrongly instead.
17. **Accent and look:** dark green-black, pale banknote green and marigold, with wide heavy type and a train-map motif. The inspiration page's dark, spacious, confident mood was used, not its layout, text or images.
18. **Animations only move things. They never start invisible**, so content stays readable if an animation fails.
19. **Website test data is recorded from the real API** (`web/src/tests/record.py`), not typed by hand.
20. **Commits use the existing Git name and email** of this computer.
21. **Version 1 is kept** as the tag `v1-demo` and the branch `v1-saved`. Version 2 is on the branch `v2`.
22. **Approval binding fails only on proof.** A known mismatch is UNSAFE. An unproven link is a warning, because values often pass through a database. `--strict-approvals` turns the warning into a failure.
23. **Permits use Ed25519 from the `cryptography` package**, so the payout service can check approvals but not create them. A permit is used up before sending: paying nobody is safer than paying twice.
24. **The same secret name and key in two Kubernetes namespaces is one credential.** Found by round 2. Treating copies as different hid open doors.
25. **Case R009 was left as a miss** rather than tuned away.
26. **Outside projects are kept out of Git and unnamed.** Some have no licence, and publishing weak spots in strangers' code would be unfair. Only counts are saved.
27. **A second, unseen set was run after the fixes.** Scoring 26 of 26 on the six projects used for fixing proves little.
28. **No route to any payout is UNKNOWN, not SAFE.** It usually means Jagrith did not understand how the code is put together. A payout on a router that is never included stays SAFE.
29. **A guard on an object known only by its declared class is unconfirmed**, because another class could be handed in. The same goes for a named guard inside the payout function, since money may move before it.
30. **One unreadable Terraform file no longer stops the scan.** The rest is checked, and the answer can no longer be SAFE.
31. **The wrong login from the second set was left as a miss**, so that the first result stays meaningful.
32. **Checking any project lives in its own package, `check/`.** The engine and its measured results did not change.
33. **Guesses are shown, not hidden.** Every function has a reason, and people can untick or add names. A function that only refuses unknown or blocked users is never offered as a login.
34. **Fixes go in front of functions, as FastAPI route dependencies.** The function body is not edited, so a fix is easy to read and to remove.
35. **An address that other services call is closed, not locked.** A new login there would break those calls. If its port cannot be closed, it is left with the reason.
36. **Added checks are closed until set up.** Without keys they refuse every payment. Failing open would be worse.
37. **Approvals are tied to the method, address and body, last ten minutes, and work once.** The used ones are kept in SQLite, so several processes on one server share them. Several servers would need a shared database.
38. **Requests that read or write files need the header `X-MoneyPath`.** Another website cannot send it, so it cannot use this local program.
39. **`.env` files are never copied.** What they set counts as unknown.
40. **The pull request check needs no setup file and blocks only what a change opens.** A project with old holes would otherwise fail on every change, and people would switch the check off.
41. **It marks lines instead of commenting by default.** Marks need read access only. A comment needs write access, so it is a choice.
42. **The Action works from an empty folder with Python in isolated mode.** Otherwise a file such as `yaml.py` in a pull request could be imported and run.
43. **A pull request is compared with the point where its work started**, so newer work on the main branch is not blamed on it.
44. **A change that Jagrith can no longer read is blocked.** If it finds nothing it can read before or after, it says "not checked", never "safe".
45. **Two engine changes came from a large real project.** A helper that returns a call to itself no longer sends the engine round for ever, and answers about the same helper with the same inputs are remembered. The full reports of all 124 benchmark cases and 12 projects were compared before and after the second change, and are identical.
46. **The approval desk joins the brake, the permits and the fixes.** They were three separate demos. The rules decide what is unusual, people decide those, and the signed answer is checked by the file that a fix adds.
47. **Ordinary payments are signed without a person, if the app is set to "unusual".** A person for every payment would make people click yes without reading.
48. **The calling app changes nothing.** A waiting payment is refused with a number, and the same request works after approval. The yes is handed out once.
49. **The desk uses a shared key for each app (HMAC), not a key pair.** It needs no extra package in somebody's project, and the engine can prove the check. The cost: whoever holds the app's key could sign for that app. The permit library shows the stronger way.
50. **The very same payment within ten minutes waits for a person**, because it may be a double click. Found by running a repaired app.
51. **Proof tests are written for people to run. Jagrith does not run them on somebody's code.** That promise is worth more than a result shown one click sooner.
52. **Every proof test sends an attack and a proper request.** Without the second, a crash would look like protection.
53. **The recorder replaces the code inside the payout function, not the function.** It works for methods, handlers and renamed imports, and does not depend on FastAPI's internals, which changed in recent versions.
54. **Settings that could lead to a real system are always replaced in the tests. Others keep the project's own values**, so that a proper request can get through.
55. **Step 3 found a bug in the fixes.** Two addresses with the amount in different places shared one limit check, which refused proper requests. A scan cannot see that. Running it can.
56. **Flask checks are turned into functions that raise, only for reading.** One set of rules then judges both frameworks. FastAPI reports did not change, except H021, whose checks inside a decorator are now understood.
57. **Flask-Login and Flask-JWT-Extended are trusted by name.** Their source is not in a project, but what they do is known. `jwt_required(optional=True)` is not trusted.
58. **Flask's session counts as proof of a login, because the server signs it. Request data does not.** Only fields with names such as `user_id` count, not a shopping cart.
59. **An approval written inside a handler is not trusted, only one in a named function.** `if user.approved` often means that the account is approved, not the payment.
60. **A payout function that checks something inside itself is never reported as proven open.** The recorder in the proof tests replaces those lines, so the test says that it cannot tell.
61. **The Flask test on outside projects had no setup file**, because that is how people use the page. It measures finding the money as well as judging the addresses.
62. **`jwt.decode(token, SECRET)` counts as a login**, because it raises unless the token was signed with the secret. Not when the check is switched off, or when the caller supplies the key.
63. **A check that applies to some addresses only is judged for each address.** `if not request.path.startswith("/v1/"): return` protects `/v1/pay` and not `/pay`.
64. **The two deeper checks warn and never block.** On their first outside try they found 0 of 6 and 4 of 18. A check that misses that much must not be a gate, and must not make an empty list look like proof.
65. **They need the line that takes money off a balance.** If the way there cannot be followed, nothing is claimed.
66. **A person with a role gets no "somebody else's money" warning**, because acting for customers may be their job. The same goes for an account whose PIN or one-time code is checked.
67. **They live outside the engine.** SAFE, UNSAFE and UNKNOWN mean what they meant before, and the benchmark did not have to be run again.
68. **A tool that an AI agent can call is a door, like a web address.** The route starts with a stranger, because the agent reads what strangers write.
69. **No login is asked for on such a tool**, because the agent uses its own. It is asked for when other computers can call the tool server directly and the library has no login set.
70. **The approval for a tool always comes from the desk.** A tool has no headers to carry a signed yes, and the AI must not be the one to bring it.
71. **The checks sit right above the function, below the library's line.** Then they run whichever way the tool is called.
72. **The example page has no real AI.** A few lines obey the ticket. That is honest, repeatable, free, and needs no key. Replaced by 76.
73. **"customer" is not read as the person who gets the money.** It could be the one who pays. The desk asks a person instead of guessing.
74. **A payout function that seems to hold large payments back is "not proven", not "missing".** Three careful outside projects were told that they had no checks. Such a hint can turn "no" into "not proven" and never into "yes".
75. **Careful projects that Jagrith cannot prove count as wrong answers in the results**, although UNKNOWN is the honest answer. Otherwise the number would look better than the tool is.
76. **The agent page has a working agent.** It thinks, uses a tool, reads the answer and goes on. A real AI model decides if there is one, and else a practice agent made of rules, which the page never calls an AI.
77. **The shop, its fake money and its checks live in the page.** Nobody can harm anybody but their own copy, nothing has to be stored, and it costs nothing. Real checks belong on a server, in front of the real tool, which is where Jagrith's fix puts them.
78. **Hosted, Python runs in the visitor's browser.** Cloudflare's free plan allows 10 ms of work for each request, and a scan needs more. This way code is not sent anywhere either.
79. **The worker brings its own instructions and tools to the model, and takes only messages from the page.** Otherwise strangers could use the free AI of this account for anything.
80. **Pyodide stays on 0.29.** In 314.0.8 its cryptography package crashes, and scrypt, which protects the PINs, is missing.
81. **A new look: one mint to lavender wash, glass cards, a violet accent and drop-down menus.** The mood follows a site that the owner likes. Its logo, pictures, words and fonts were not used.
82. **Glass gives way when somebody asks for less transparency or motion**, and text on it is checked for contrast.
83. **The link box on the home page hands its link over inside the page, not in the address.** Otherwise a link from somewhere else could start a download.
84. **The product is now called Jagrith. It was MoneyPath.** Only what people read has changed. The commands, packages, `moneypath.yaml`, the generated files and the `MONEYPATH_` settings keep their names, because projects that were already fixed depend on them.
85. **`wrangler deploy` builds the site itself.** Cloudflare's GitHub connection first uploaded the unbuilt files, and visitors saw a blank page. With the build in `wrangler.jsonc` it needs no settings in the dashboard.
86. **Every option has its own page: how it works, what you get, an example, its limits, and a way to try it.** The limits get as much room as the strengths. All texts live in one file, `web/src/lib/features.ts`, and a test makes sure that each option has a page and a scene.
87. **Everything moves by itself, without a pause button.** The owner wants it to run always. It also moves on computers that ask for less motion: the first version stood still there, and so the owner, whose Windows has animations switched off, saw a frozen site. The price is that people who get dizzy from movement cannot stop it. The cards wait only while somebody uses them with the keyboard. The scenes are drawn by the page, not videos, so they stay sharp, small and readable for screen readers.
88. **A built-in approval counts only if a person gives the answer.** Jagrith reads the setting (`needs_approval`, `interrupt_on`, `interrupt()`, `requires_approval`, `require_confirmation`, `requires_confirmation`), and then looks for every place in the project that says yes. The weakest one decides.
89. **A person who sees every payment also covers the amount limit**, if the amount is shown to them. If only payments above a limit are shown, the limit counts and the approval is "not proven", because many small payments still go without a person.
90. **An agent library whose tools cannot be read gives UNKNOWN.** Before, Pydantic AI and Google ADK were not seen at all, and the answer was SAFE.
91. **Two parts of the hosted site use live data: pull requests from GitHub, and shared rooms for the payout brake.** They were the two that felt least real: one only had prepared examples, the other lived alone in one browser.
92. **The page asks GitHub itself, and the worker only passes on ZIP files.** GitHub counts questions per address, and all visitors together would use up the worker's share.
93. **A live room is a Durable Object, and its rules are a second copy in JavaScript.** Python cannot run there for free. Recorded steps make sure that both copies decide the same.
94. **A room needs no account.** Its link is the key. That is fine for trying and not for real money, and the page says so.
95. **A missing script gets "not found", never the home page.** While a new version went online, browsers could keep the home page as a script for a year, and showed a blank page. A page that notices a missing script now loads it freshly and starts again.
96. **An address counts together with its file when two versions are compared.** Before, an open address in one service hid the same new address in another, and the change passed.
97. **Checks and payouts are proposed by what the code does, not only by their names.** A login called `signed_in` and a payout called `send_salary` were missed before, so correct code was called UNSAFE and one open address SAFE. The engine still reads every proposed check and has to confirm it.
98. **The examples are real files with promised answers.** They live in `demo/examples`, and a test runs each one, and each change that the page offers.
99. **More to do on each page, and no page fewer.** A smaller site with four tools was tried on 23 December 2026. The owner preferred all nine options, with the new examples added to them. The trial is kept in the branch `smaller-site`.
100. **The Python files of the hosted site carry their fingerprint in their name.** They were kept by browsers for a day under one name. After an update, returning visitors had a new page with old Python, and saw "Method Not Allowed".
