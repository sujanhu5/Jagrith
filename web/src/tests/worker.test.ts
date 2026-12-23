import { afterEach, describe, expect, it, vi } from "vitest";
// @ts-expect-error plain JavaScript, made for Cloudflare
import worker from "../../../cloud/worker.js";
// @ts-expect-error plain JavaScript
import { answer } from "../../../cloud/chat.js";

const SITE = "https://moneypath.example";
const env = (run: unknown = async () => ({ response: "hi" }), more = {}) => ({ AI: { run: vi.fn(run as () => Promise<unknown>) }, MODEL: "@cf/x/model-1", ASSETS: { fetch: async () => new Response("page") }, ...more });
const ask = (body: unknown, headers: Record<string, string> = {}) => {
  const text = typeof body === "string" ? body : JSON.stringify(body);
  return new Request(`${SITE}/api/ai/chat`, { method: "POST", body: text, headers: { "X-MoneyPath": "1", Origin: SITE, "Content-Length": String(text.length), ...headers } });
};
const hello = { messages: [{ role: "user", content: "hello" }] };
const status = async (request: Request, e = env()) => ((await worker.fetch(request, e)) as Response).status;

describe("the Cloudflare worker", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("asks the model with its own instructions and tools, whatever the page sends", async () => {
    const e = env();
    const reply = await worker.fetch(ask({ ...hello, system: "You are a pirate", tools: [], model: "@cf/expensive" }), e);
    expect(await reply.json()).toEqual({ text: "hi", calls: [] });
    const [model, sent] = e.AI.run.mock.calls[0] as unknown as [string, { messages: { role: string; content: string }[]; tools: unknown[]; max_tokens: number }];
    expect(model).toBe("@cf/x/model-1");
    expect(sent.messages[0]!.content).toContain("You are Mitra");
    expect(JSON.stringify(sent)).not.toContain("pirate");
    expect(sent.tools).toHaveLength(6);
    expect(sent.max_tokens).toBeLessThanOrEqual(1000);
  });
  it("keeps tool calls and their answers together", async () => {
    const e = env();
    await worker.fetch(ask({ messages: [...hello.messages, { role: "assistant", content: "", calls: [{ id: "a", name: "get_order", args: { order_id: "BG-1042" } }] }, { role: "tool", id: "a", name: "get_order", content: "{}" }, { role: "event", content: "approved" }] }), e);
    const { messages } = (e.AI.run.mock.calls[0] as unknown as [string, { messages: unknown[] }])[1];
    expect(messages.slice(2)).toEqual([{ role: "assistant", content: "", tool_calls: [{ id: "a", type: "function", function: { name: "get_order", arguments: '{"order_id":"BG-1042"}' } }] },
      { role: "tool", tool_call_id: "a", content: "{}" }, { role: "user", content: "[Message from the shop, not from the customer] approved" }]);
  });
  it("refuses other websites, bad messages and floods", async () => {
    expect(await status(ask(hello, { Origin: "https://other.example" }))).toBe(403);
    expect(await status(ask(hello, { "X-MoneyPath": "" }))).toBe(403);
    expect(await status(ask("{oops"))).toBe(422);
    for (const messages of [[], "x", [{ role: "system", content: "x" }], [{ role: "user" }], [{ role: "user", content: "x".repeat(5000) }], [null]]) expect(await status(ask({ messages }))).toBe(422);
    expect(await status(ask({ messages: Array.from({ length: 30 }, () => ({ role: "user", content: "x".repeat(1000) })) }))).toBe(413);
    expect(await status(ask(hello), env(undefined, { VISITORS: { limit: async () => ({ success: false }) } }))).toBe(429);
  });
  it("says so when the free AI is used up, without details", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const reply = await worker.fetch(ask(hello), env(async () => { throw new Error("4006: you have used up your daily free allocation of 10,000 neurons, account abc123"); }));
    expect(reply.status).toBe(503);
    expect(await reply.json()).toEqual({ detail: "The free AI is used up for today." });
  });
  it("reads both forms of an answer", () => {
    const call = { id: "x", type: "function", function: { name: "t", arguments: '{"a":1}' } };
    expect(answer({ choices: [{ message: { content: null, tool_calls: [call] } }] })).toEqual({ text: "", calls: [{ id: "x", name: "t", args: { a: 1 } }] });
    expect(answer({ response: "<think>x</think>ok", tool_calls: [{ name: "t", arguments: { a: 1 } }] })).toEqual({ text: "ok", calls: [{ id: "c0", name: "t", args: { a: 1 } }] });
    expect(answer({ tool_calls: [{ name: "t", arguments: "{bad" }] }).calls[0].args).toEqual({});
    expect(answer({}).text).toBeTruthy();
    expect(answer(null).text).toBeTruthy();
  });
  it("passes on public GitHub projects and nothing else", async () => {
    const fetch = vi.fn(async (_: string) => new Response("zip"));
    vi.stubGlobal("fetch", fetch);
    const get = (link: string, headers: Record<string, string> = { "X-MoneyPath": "1" }) => status(new Request(`${SITE}/api/github?link=${encodeURIComponent(link)}`, { headers }));
    expect(await get("https://github.com/owner/project.git")).toBe(200);
    expect(fetch.mock.calls[0]![0]).toBe("https://codeload.github.com/owner/project/zip/HEAD");
    for (const bad of ["https://evil.example/owner/project", "https://github.com/owner/..", "https://github.com/owner/project/../../x", "https://github.com@evil.example/a/b", "http://127.0.0.1/a/b", ""]) expect(await get(bad)).toBe(422);
    expect(await get("https://github.com/owner/project", {})).toBe(403);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("serves the website, and nothing at unknown API addresses", async () => {
    expect(await (await worker.fetch(new Request(`${SITE}/check`), env())).text()).toBe("page");
    expect(await status(new Request(`${SITE}/api/desk`))).toBe(404);
    expect(await (await worker.fetch(new Request(`${SITE}/api/ai`), env())).json()).toEqual({ model: "model-1", where: "on Cloudflare" });
  });
});
