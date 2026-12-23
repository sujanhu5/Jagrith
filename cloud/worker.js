/** MoneyPath on Cloudflare. The website is served as files. This worker only asks the AI model and passes on public GitHub projects. */
import { SYSTEM, TOOLS } from "../web/src/agent/prompt";
import { answer, conversation, Refused } from "./chat.js";

const json = (value, status = 200) => Response.json(value, { status, headers: { "Cache-Control": "no-store" } });
const MAX_BODY = 40_000;

async function chat(request, env) {
  // Only this website may ask, so that nobody else uses up the free AI of this account.
  if (request.headers.get("X-MoneyPath") !== "1" || request.headers.get("Origin") !== new URL(request.url).origin) throw new Refused(403, "Only the MoneyPath page may ask this.");
  if (Number(request.headers.get("Content-Length") ?? MAX_BODY + 1) > MAX_BODY) throw new Refused(413, "This chat is too long. Start again.");
  const visitor = request.headers.get("CF-Connecting-IP") ?? "unknown";
  if (env.VISITORS && !(await env.VISITORS.limit({ key: visitor })).success) throw new Refused(429, "That was fast. The real AI needs a minute.");
  let body;
  try { body = await request.json(); } catch { throw new Refused(422, "This is not JSON."); }
  const messages = conversation(body, SYSTEM);
  try {
    return json(answer(await env.AI.run(env.MODEL, { messages, tools: TOOLS, max_tokens: 500, temperature: 0.3 })));
  } catch (error) {
    console.error("The model failed:", String(error?.message ?? error).slice(0, 300));
    throw new Refused(503, /neuron|limit|quota|429/i.test(String(error?.message)) ? "The free AI is used up for today." : "The real AI did not answer.");
  }
}

const PROJECT = /^(?:https?:\/\/)?(?:www\.)?github\.com\/([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?\/?$/;
const MAX_ZIP = 20_000_000;

/** The ZIP of one public project, passed through without being kept. Other addresses cannot be asked for. */
async function github(request, env) {
  if (request.headers.get("X-MoneyPath") !== "1" || !["same-origin", null].includes(request.headers.get("Sec-Fetch-Site"))) throw new Refused(403, "Only the MoneyPath page may ask this.");
  const match = PROJECT.exec(new URL(request.url).searchParams.get("link")?.trim() ?? "");
  if (!match || /^\.{1,2}$/.test(match[2])) throw new Refused(422, "Give the link of a public project, such as https://github.com/owner/project");
  if (env.VISITORS && !(await env.VISITORS.limit({ key: `zip ${request.headers.get("CF-Connecting-IP")}` })).success) throw new Refused(429, "That was fast. Wait a minute and try again.");
  const got = await fetch(`https://codeload.github.com/${match[1]}/${match[2]}/zip/HEAD`, { headers: { "User-Agent": "moneypath" }, redirect: "manual" });
  if (!got.ok) throw new Refused(404, "GitHub has no public project at this link.");
  let size = 0;
  const count = new TransformStream({ transform(part, out) { size += part.byteLength; if (size > MAX_ZIP) out.error(new Error("too large")); else out.enqueue(part); } });
  return new Response(got.body.pipeThrough(count), { headers: { "Content-Type": "application/zip", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    try {
      if (pathname === "/api/ai" && request.method === "GET") return json({ model: env.AI ? env.MODEL.split("/").pop() : null, where: "on Cloudflare" });
      if (pathname === "/api/ai/chat" && request.method === "POST") return await chat(request, env);
      if (pathname === "/api/github" && request.method === "GET") return await github(request, env);
      if (pathname.startsWith("/api/")) throw new Refused(404, "There is nothing at this address.");
      return env.ASSETS.fetch(request);
    } catch (error) {
      if (error instanceof Refused) return json({ detail: error.message }, error.status);
      throw error;
    }
  },
};
