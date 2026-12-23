# Host Jagrith on Cloudflare for free

You need a free [Cloudflare account](https://dash.cloudflare.com/sign-up), Node.js 22.12 or newer, and this project. No payment card is needed for the free plan.

## Put it online from GitHub

Cloudflare can build the site from your GitHub project, and again after every push.

1. In the Cloudflare dashboard open **Workers & Pages**, create an application, and choose your GitHub project.
2. Keep the settings: no build command, `npx wrangler deploy` as the deploy command, and `/` as the root directory. The name has to be the same as `name` in `wrangler.jsonc`, which is `jagrith`.
3. Deploy. `wrangler.jsonc` tells Cloudflare to build the site first, which takes about a minute.

A blank page means that the files were uploaded without being built. Check that the root directory is `/`.

## Put it online from your computer

Run these in PowerShell, one at a time, from the project folder:

```powershell
cd web
npm.cmd ci
cd ../cloud
npm.cmd ci
npx.cmd wrangler login
npm.cmd run deploy
```

`wrangler login` opens your browser and asks you to allow it. The last command builds the site, tests that it starts, uploads it, and shows its address, such as `https://jagrith.your-name.workers.dev`.

To put a new version online, run `npm.cmd run deploy` again in the `cloud` folder.

## Try it on your computer first

```powershell
npm.cmd run try
```

Asking the real AI needs `wrangler login` here too, and counts towards your free amount. Without an account, `npm.cmd run build` and then `npm.cmd run preview` shows the same site with the practice agent.

## What runs where

| Part | Where it runs |
| --- | --- |
| The pages | Files on Cloudflare. Requests for them are free |
| Scanning, fixes, approvals, demos | In the visitor's browser, with Python made for browsers ([Pyodide](https://pyodide.org)). Code that they check is not sent anywhere |
| The agent's shop, fake money and checks | In the visitor's browser |
| The AI model | Workers AI. Only the chat with the made-up agent is sent to it |
| A public GitHub project by its link | The worker passes the ZIP on and keeps nothing |
| The list of pull requests | The page asks GitHub directly. GitHub sees the visitor's address and allows 60 questions an hour |
| Live rooms of the payout brake | A Durable Object for each room, with a small database. It keeps the payments sent to it, and deletes itself after three quiet days |

## What is free, and what happens at the end of it

Checked in December 2026. See [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/) and [Workers limits](https://developers.cloudflare.com/workers/platform/limits/).

- **AI:** 10,000 neurons a day. One message to the agent needs about four requests to the model, which should allow around 100 messages a day. This is an estimate. After that the practice agent takes over until the next day.
- **Requests to the worker:** 100,000 a day.
- **Live rooms:** 100,000 messages a day, and 5 GB of storage. An open page that hears nothing costs nothing. After the limit, rooms stop until the next day.
- On the free plan nothing is billed. If you ever move to the paid plan, more AI use costs money, so set a limit there first.

Each visitor may ask the model 20 times a minute, so that one person cannot use it all up quickly.

To use another model, change `MODEL` in `wrangler.jsonc` to one that can call functions. `@cf/ibm-granite/granite-4.0-h-micro` is about four times cheaper and less clever.

## Connect an app to a live room

Open **Payout brake** on the site, open a room, and choose **Connect your own app** for ready-made lines in PowerShell, curl and Python.

- `POST /api/live/<room>/payouts` with `{"recipient": "Asha Traders", "amount_paise": 180000}`, the app key as `Authorization: Bearer`, and a new `Idempotency-Key` for each payout. The answer has an `id` and a `status`: `allowed` or `paused`.
- `GET /api/live/<room>/payouts/<id>` says `approved` or `rejected` once people have decided.

A room takes 60 requests a minute and 20 open screens. Names are not checked and everybody with the link can approve, so use it to try things, and not for real money or real names.

## What is different from your own computer

- The first scan takes about five seconds longer, while Python starts. It loads about 20 MB once, less when compressed.
- Everything is forgotten when the page is closed, also approvals and people. Live rooms are the exception.
- A folder cannot be checked by its path, only a ZIP file or a GitHub link. Real apps cannot connect to the approval desk of the hosted site. They can connect to a live room of the payout brake.
