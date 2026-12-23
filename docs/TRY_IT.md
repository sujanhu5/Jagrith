# Try MoneyPath on your own project

Thank you for helping. It takes about 30 minutes, and **what MoneyPath gets wrong is the most useful thing you can tell me**. So far its builder wrote both the tool and the expected answers. You did not, so your answer counts for more.

## Does your project fit?

- It is written in Python with **FastAPI** or **Flask**.
- It has at least one address that moves money: a payout, transfer, withdrawal, refund, or wallet balance.
- You are allowed to use its code this way. For code from work, ask first.

## Is it safe for my code?

- Everything runs on your computer. For a folder or a ZIP file, MoneyPath sends nothing anywhere.
- Your code is read, and never run or installed. `.env` files are not copied.
- MoneyPath keeps its own copy of what it checked in its `data/checks` folder. Delete the MoneyPath folder when you are done.
- Your project changes only if you click **Write into my folder** and then say yes again. You do not need that for this test.

## 1. Write your answers first

Do this **before** you scan. Otherwise it is easy to agree with whatever the tool says. For each address that can make money leave:

| Address | Needs a login? | Has an amount limit? | Needs an approval? |
| --- | --- | --- | --- |
| `POST /withdraw` | yes | no | no |

## 2. Start MoneyPath

You need Python 3.11 or newer, Node.js 22 or newer, and Git. In PowerShell on Windows:

```powershell
git clone https://github.com/sujanhu5/Moneypath.git
cd Moneypath
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[api]"
cd web
npm.cmd ci
npm.cmd run build
cd ..
.\.venv\Scripts\moneypath-api
```

On Linux or macOS, use `python3 -m venv .venv`, then `.venv/bin/` instead of `.\.venv\Scripts\`, and `npm` instead of `npm.cmd`.

Open <http://127.0.0.1:8787/check>. Press Ctrl+C in the terminal to stop.

## 3. Scan and compare

Give it your folder or a ZIP file. Then compare its list with yours:

1. Did it **find** every address on your list?
2. Did it list addresses that **cannot** move money?
3. Is it **right** about the login, the limit and the approval of each one?
4. Look at **Whose money, and spent only once?** Is anything there real? Do you know of a case that it missed?

The worst mistake is an open address that it calls SAFE. Please look for that one first.

## 4. Send what you found

**Do not send code, the project's name, or the address of a live system.** If MoneyPath found a real hole, fix it before you tell anybody about it.

Copy this, fill it in, and send it to the person who asked you:

```text
Framework (FastAPI, Flask, or tools for an AI agent):
About how many Python files:
Did it start and finish (if not, the message it showed):

Addresses that move money, on my own list:
Of those, found by MoneyPath:
Addresses it listed that cannot move money:
Login, limit or approval read wrongly:
An open address it called SAFE (yes or no):
Somebody else's money / the same money twice, real warnings:
The same, false warnings:
The same, real cases it missed:

What was confusing:
Would you use it on your pull requests, and why or why not:
May these numbers be published, without my name or the project (yes or no):
```

Or use the [feedback form on GitHub](https://github.com/sujanhu5/Moneypath/issues/new?template=feedback.yml). **Everybody can read what you write there.** For anything private, send the text above instead.
