import { createRequire } from "node:module";
import { afterEach, describe, expect, it, vi } from "vitest";
// @ts-expect-error plain JavaScript, made for Cloudflare
import { digest, KNOWN, Room, RULES } from "../../../cloud/room.js";
// @ts-expect-error plain JavaScript
import worker from "../../../cloud/worker.js";
import recorded from "./brake_steps.json";

type Row = Record<string, string | number | null>;
const { DatabaseSync } = createRequire(import.meta.url)("node:sqlite") as { DatabaseSync: new (at: string) => { exec(q: string): void; prepare(q: string): { all(...v: unknown[]): Row[] } } };
const SITE = "https://jagrith.example";

/** Stands in for one browser that is connected to the room. */
class Screen {
  heard: Record<string, any>[] = []; closed: [number, string] | null = null; private note: unknown = null;
  send(text: string) { this.heard.push(JSON.parse(text)); }
  close(code: number, why: string) { this.closed = [code, why]; }
  serializeAttachment(v: unknown) { this.note = v; }
  deserializeAttachment() { return this.note; }
  get last() { return this.heard.at(-1)!; }
  get problem() { return this.heard.findLast((h) => h.problem)?.problem as string; }
}
/** Cloudflare's storage, on the SQLite that comes with Node. */
function made() {
  const db = new DatabaseSync(":memory:"), screens: Screen[] = [], alarms: number[] = [];
  let gone = false;
  const ctx = { getWebSockets: () => screens.filter((s) => !s.closed), acceptWebSocket: (s: Screen) => screens.push(s),
    storage: { setAlarm: async (t: number) => { alarms.push(t); }, deleteAll: async () => { gone = true; },
      sql: { exec: (q: string, ...v: unknown[]) => { if (!v.length && q.includes(";")) { db.exec(q); return { toArray: () => [] }; } const rows = db.prepare(q).all(...v).map((r) => ({ ...r })); return { toArray: () => rows }; } } } };
  return { room: new Room(ctx), screens, alarms, isGone: () => gone };
}
const TOKEN = "t".repeat(48), KEY = `app_${"k".repeat(48)}`;
async function opened(now?: number) {
  const all = made();
  await all.room.open({ people: await digest(TOKEN), app: await digest(KEY), now });
  const join = async (name: string, device = `device-of-${name}-000000`) => { const s = new Screen(); all.screens.push(s); await all.room.webSocketMessage(s, JSON.stringify({ do: "join", token: TOKEN, device, name })); return s; };
  const app = (body: unknown, more: { key?: string; once?: string; path?: string; method?: string } = {}) => all.room.fetch(new Request(`${SITE}/api/live/x/payouts${more.path ?? ""}`, {
    method: more.method ?? "POST", headers: { Authorization: `Bearer ${more.key ?? KEY}`, "Idempotency-Key": more.once ?? crypto.randomUUID() }, body: more.method === "GET" ? undefined : JSON.stringify(body) })) as Promise<Response>;
  const say = (s: Screen, message: object) => all.room.webSocketMessage(s, JSON.stringify(message));
  return { ...all, join, app, say };
}
const RISKY = { recipient: "Quick Cash Desk", amount_paise: 900_000 }, LARGE = { recipient: "Meera Logistics", amount_paise: 3_200_000 };

describe("a live room", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("decides exactly like the brake that runs in Python", async () => {
    expect(RULES).toEqual(recorded.rules);
    expect(KNOWN).toEqual(recorded.history);
    const { room } = await opened(recorded.start);
    let n = 0, checked = 0;
    for (const s of recorded.steps as { at: number; answer?: number; yes?: boolean; recipient?: string; amount_paise?: number; status?: string; reasons?: unknown }[]) {
      if (s.answer !== undefined) {
        const id = s.answer + KNOWN.length;
        for (const device of ["one", "two"]) room.answer({ device, name: device }, id, s.yes, s.at);
        continue;
      }
      const { payout } = room.ask({ recipient: s.recipient, amount_paise: s.amount_paise }, `step-${n++}-key`, "app", s.at);
      expect({ status: payout.status, reasons: JSON.parse(payout.reasons.replaceAll("₹", "Rs ")) }).toEqual({ status: s.status, reasons: s.reasons });
      checked++;
    }
    expect(checked).toBeGreaterThan(100);
  });
  it("shows a payment on every screen at once, and tells the app what a person said", async () => {
    const { join, app, say } = await opened();
    const laptop = await join("Priya"), phone = await join("Ravi");
    const asked = await app(RISKY), payout = await asked.json();
    expect([asked.status, payout.status]).toEqual([201, "paused"]);
    for (const s of [laptop, phone]) expect(s.last.payouts[0]).toMatchObject({ id: payout.id, status: "paused", source: "Your app" });
    expect(laptop.last.people).toEqual([{ name: "Priya", you: true }, { name: "Ravi", you: false }]);
    await say(phone, { do: "answer", payout: payout.id, yes: true });
    expect(laptop.last.payouts[0]).toMatchObject({ status: "approved", answers: [{ name: "Ravi", yes: true }] });
    expect(await (await app(null, { method: "GET", path: `/${payout.id}` })).json()).toMatchObject({ status: "approved" });
    await say(laptop, { do: "answer", payout: payout.id, yes: false });
    expect(laptop.problem).toMatch(/Somebody was faster/);
  });
  it("wants two people for much money, and one no is enough", async () => {
    const { join, app, say } = await opened();
    const a = await join("Priya"), b = await join("Ravi");
    const { id } = await (await app(LARGE)).json();
    await say(a, { do: "answer", payout: id, yes: true });
    expect(b.last.payouts[0]).toMatchObject({ status: "paused", yours: false });
    await say(a, { do: "answer", payout: id, yes: true });
    expect(a.problem).toMatch(/second person/);
    expect(b.last.payouts[0].status).toBe("paused");
    await say(b, { do: "answer", payout: id, yes: true });
    expect(a.last.payouts[0].status).toBe("approved");
    const next = await (await app(LARGE)).json();
    await say(b, { do: "answer", payout: next.id, yes: false });
    expect(a.last.payouts[0].status).toBe("rejected");
  });
  it("lets an app only ask: its key opens no screen, and other keys nothing", async () => {
    const { app, room, screens } = await opened();
    for (const key of [TOKEN, `app_${"x".repeat(48)}`, ""]) expect((await app(RISKY, { key })).status).toBe(401);
    const thief = new Screen(); screens.push(thief);
    await room.webSocketMessage(thief, JSON.stringify({ do: "join", token: KEY, device: "d".repeat(20), name: "x" }));
    expect(thief.closed?.[0]).toBe(4001);
    const early = new Screen(); screens.push(early);
    await room.webSocketMessage(early, JSON.stringify({ do: "answer", payout: 4, yes: true }));
    expect(early.closed?.[0]).toBe(4001);
    expect(early.heard).toEqual([]);
  });
  it("tells nothing to a screen that has not joined", async () => {
    const { app, screens } = await opened(), quiet = new Screen();
    screens.push(quiet);
    await app(RISKY);
    expect(quiet.heard).toEqual([]);
  });
  it("pays the same request once, and refuses bad ones", async () => {
    const { app } = await opened();
    const first = await (await app(RISKY, { once: "one-key-123" })).json(), again = await app(RISKY, { once: "one-key-123" });
    expect([again.status, await again.json()]).toEqual([200, { ...first, replayed: true }]);
    expect((await app({ ...RISKY, amount_paise: 1 }, { once: "one-key-123" })).status).toBe(409);
    for (const bad of [null, [], {}, { recipient: "x" }, { ...RISKY, amount_paise: 10.5 }, { ...RISKY, amount_paise: "900000" }, { ...RISKY, amount_paise: -5 }, { ...RISKY, amount_paise: 1e15 }, { ...RISKY, recipient: " \u0000 " }]) expect((await app(bad)).status).toBe(422);
    expect((await app(RISKY, { once: "short" })).status).toBe(422);
    expect((await app({ ...RISKY, note: "x".repeat(3000) })).status).toBe(413);
  });
  it("follows the numbers that people set, and refuses nonsense", async () => {
    const { app, join, say } = await opened(), a = await join("Priya"), b = await join("Ravi");
    const mine = { large_amount_paise: 100_000, new_recipient_paise: 50_000, speed_count: 2, total_paise: 900_000 };
    await say(a, { do: "rules", rules: mine });
    expect(b.last).toMatchObject({ rules: mine, ruled_by: "Priya" });
    expect(await (await app({ recipient: "Asha Traders", amount_paise: 100_000 })).json()).toMatchObject({ status: "paused", needs: 2 });
    await app({ recipient: "Asha Traders", amount_paise: 100 });
    expect((await (await app({ recipient: "Asha Traders", amount_paise: 100 })).json()).reasons[0].text).toBe("This is request 3 within 60 seconds. The usual most is 2.");
    for (const bad of [null, {}, { ...mine, speed_count: 0 }, { ...mine, speed_count: 1.5 }, { ...mine, total_paise: "5" }, { ...mine, large_amount_paise: 1e18 }]) { await say(a, { do: "rules", rules: bad }); expect(a.problem).toBe("These numbers cannot be used."); a.heard = []; }
    await say(a, { do: "answer", payout: 0, yes: true });
    expect(a.last.rules).toMatchObject(mine);
  });
  it("stops floods", async () => {
    const { app } = await opened();
    const all = await Promise.all(Array.from({ length: 65 }, () => app({ recipient: "Asha Traders", amount_paise: 100 })));
    expect(all.filter((r) => r.status === 201)).toHaveLength(60);
    expect(all.filter((r) => r.status === 429)).toHaveLength(5);
  });
  it("forgets everything after three quiet days, and not before", async () => {
    const start = 1_800_000_000_000, { room, alarms, isGone, join } = await opened(start), day = 86_400_000;
    expect(alarms).toEqual([start + 3 * day]);
    room.ask(RISKY, "later-key-1", "app", start + day);
    await room.alarm(undefined, start + 3 * day);
    expect([isGone(), alarms.at(-1)]).toEqual([false, start + 4 * day]);
    room.keep("last", start);
    const s = await join("Priya");
    room.keep("last", start);
    await room.alarm(undefined, start + 4 * day);
    expect([isGone(), s.closed?.[0]]).toEqual([true, 4004]);
  });
  it("has no answer for a room that was never opened", async () => {
    const { room } = made();
    expect((await room.fetch(new Request(`${SITE}/api/live/x/payouts/1`))).status).toBe(404);
  });
});

describe("the way to the rooms", () => {
  const env = () => { const seen: string[] = []; return { seen, ASSETS: { fetch: async () => new Response("page") }, ROOMS: { idFromName: (n: string) => n, get: (id: string) => ({ fetch: async (r: Request | string) => { seen.push(id); return new Response("{}", { status: typeof r === "string" ? 201 : 200 }); } }) } }; };
  const go = async (path: string, init: RequestInit = {}, e = env()) => ({ reply: await worker.fetch(new Request(SITE + path, init), e) as Response, e });
  const own = { "X-MoneyPath": "1", Origin: SITE };
  it("opens rooms only for this site, with long random secrets", async () => {
    expect((await go("/api/live", { method: "POST" })).reply.status).toBe(403);
    expect((await go("/api/live", { method: "POST", headers: { ...own, Origin: "https://evil.example" } })).reply.status).toBe(403);
    const { reply, e } = await go("/api/live", { method: "POST", headers: own }), made = await reply.json() as { room: string; token: string; key: string };
    expect([made.room.length, made.token.length, made.key.length]).toEqual([24, 48, 52]);
    expect(e.seen).toEqual([made.room]);
  });
  it("lets no other website join, and no strange address through", async () => {
    const room = "a".repeat(24);
    expect((await go(`/api/live/${room}/socket`, { headers: { Origin: "https://evil.example" } })).reply.status).toBe(403);
    expect((await go(`/api/live/${room}/payouts`, { method: "POST", body: "{}" })).reply.status).toBe(200);
    for (const bad of [`/api/live/${room}/open`, "/api/live/short/payouts", `/api/live/${room}/payouts/1/2`, "/api/live"]) expect((await go(bad)).reply.status).toBe(404);
  });
  it("never answers a missing script with a web page, because browsers would keep it", async () => {
    for (const file of ["/assets/index-old.js", "/py/x.wasm", "/ready/x.json", "/thing.png"]) { const { reply } = await go(file); expect([reply.status, reply.headers.get("cache-control")]).toEqual([404, "no-store"]); }
    expect(await (await go("/features/permits")).reply.text()).toBe("page");
  });
  it("fetches one version of a project, and only by its full number", async () => {
    const fetch = vi.fn(async (_: string) => new Response("zip")); vi.stubGlobal("fetch", fetch);
    const get = async (at: string) => (await go(`/api/github?link=https://github.com/o/p&at=${at}`, { headers: { "X-MoneyPath": "1" } })).reply.status;
    expect(await get("a".repeat(40))).toBe(200);
    expect(fetch.mock.calls[0]![0]).toBe(`https://codeload.github.com/o/p/zip/${"a".repeat(40)}`);
    for (const bad of ["main", "../../x", "a".repeat(39)]) expect(await get(bad)).toBe(422);
    vi.unstubAllGlobals();
  });
});
