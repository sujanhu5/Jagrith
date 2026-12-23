/** One live room of the payout brake. Apps ask, the four rules decide, and people on any device answer.
 *
 * Every room is an object of its own at Cloudflare, with a small database. It takes one message at a time, so two requests in
 * the same moment cannot slip past the totals together. No money moves here: the room only gives an answer to the app.
 */
export const RULES = { large_amount_paise: 2_500_000, new_recipient_paise: 500_000, speed_count: 5, speed_window_ms: 60_000, total_paise: 10_000_000, total_window_ms: 86_400_000 };
export const KNOWN = [["Asha Traders", 180_000], ["Kiran Print House", 420_000], ["Meera Logistics", 950_000]];
export const MAX_PAISE = 10 ** 12;
const BOUNDS = { large_amount_paise: [100, MAX_PAISE], new_recipient_paise: [100, MAX_PAISE], speed_count: [1, 50], total_paise: [100, MAX_PAISE] };
const KEEP = 500, ASKS_A_MINUTE = 60, MOST_SCREENS = 20, IDLE_MS = 3 * 86_400_000;

export const rupees = (paise) => `₹${(paise / 100).toLocaleString("en-IN", { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 })}`;
const clean = (text, most) => typeof text === "string" ? text.replace(/[\p{C}\s]+/gu, " ").trim().slice(0, most) : "";
export const digest = async (text) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))].map((b) => b.toString(16).padStart(2, "0")).join("");
const reply = (value, status = 200) => Response.json(value, { status, headers: { "Cache-Control": "no-store" } });

export class Room {
  constructor(ctx) {
    this.ctx = ctx;
    this.sql = ctx.storage.sql;
    // Answered without waking the room, so an open page costs nothing while nothing happens.
    if (typeof WebSocketRequestResponsePair !== "undefined") ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('{"do":"ping"}', '{"pong":true}'));
    this.sql.exec(`CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS payouts (id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, recipient TEXT NOT NULL, amount INTEGER NOT NULL CHECK (amount > 0),
        source TEXT NOT NULL, status TEXT NOT NULL, reasons TEXT NOT NULL, needs INTEGER NOT NULL, created INTEGER NOT NULL, done INTEGER);
      CREATE TABLE IF NOT EXISTS answers (payout INTEGER NOT NULL, device TEXT NOT NULL, name TEXT NOT NULL, yes INTEGER NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (payout, device));`);
  }

  rows(query, ...values) { return this.sql.exec(query, ...values).toArray(); }
  fact(name) { return this.rows("SELECT value FROM facts WHERE name = ?", name)[0]?.value; }
  keep(name, value) { this.sql.exec("INSERT INTO facts VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value", name, String(value)); }

  async fetch(request) {
    const { pathname } = new URL(request.url), [, action, number] = /\/(open|socket|payouts)(?:\/(\d{1,9}))?$/.exec(pathname) ?? [];
    if (action === "open") return this.open(await request.json());
    if (!this.fact("people")) return reply({ detail: "There is no such room. It may have been unused for three days." }, 404);
    if (action === "socket") return this.socket(request);
    const key = /^Bearer ([\w-]{20,80})$/.exec(request.headers.get("Authorization") ?? "")?.[1];
    if (!key || (await digest(key)) !== this.fact("app")) return reply({ detail: "The app key is wrong or missing." }, 401);
    if (number && request.method === "GET") {
      const found = this.rows("SELECT * FROM payouts WHERE id = ?", +number)[0];
      return found ? reply(this.show(found)) : reply({ detail: "There is no such payout." }, 404);
    }
    if (number || request.method !== "POST") return reply({ detail: "Send a payout with POST, or read one with GET." }, 405);
    const text = await request.text();
    if (text.length > 2000) return reply({ detail: "This request is too long." }, 413);
    let body;
    try { body = JSON.parse(text); } catch { return reply({ detail: "This is not JSON." }, 422); }
    const result = this.ask(body, request.headers.get("Idempotency-Key"), "Your app");
    if (result.payout && !result.again) this.tell();
    return result.payout ? reply({ ...this.show(result.payout), replayed: !!result.again }, result.again ? 200 : 201) : reply({ detail: result.detail }, result.status);
  }

  async open({ people, app, now = Date.now() }) {
    if (this.fact("people")) return reply({ detail: "This room exists." }, 409);
    this.keep("people", people); this.keep("app", app); this.keep("last", now);
    KNOWN.forEach(([name, amount], i) => this.sql.exec("INSERT INTO payouts (key, recipient, amount, source, status, reasons, needs, created, done) VALUES (?, ?, ?, 'history', 'allowed', '[]', 0, ?, 0)",
      `history ${i}`, name, amount, now - 2 * RULES.total_window_ms + i));
    await this.ctx.storage.setAlarm(now + IDLE_MS);
    return reply({ ok: true }, 201);
  }

  /** Nobody used the room for three days: forget everything. */
  async alarm(_, now = Date.now()) {
    const end = Number(this.fact("last") ?? 0) + IDLE_MS;
    if (end > now) return this.ctx.storage.setAlarm(end);
    this.ctx.getWebSockets().forEach((s) => s.close(4004, "This room was unused for three days."));
    await this.ctx.storage.deleteAll();
  }

  // -- the rules, the same four as in api/moneypath_api/brake.py -------------
  /** The numbers can be changed in each room. The two lengths of time stay. */
  rules() { return { ...RULES, ...JSON.parse(this.fact("rules") ?? "{}") }; }
  setRules(wanted, name) {
    const next = {};
    for (const [key, [least, most]] of Object.entries(BOUNDS)) {
      const value = wanted?.[key];
      if (!Number.isSafeInteger(value) || value < least || value > most) return "These numbers cannot be used.";
      next[key] = value;
    }
    this.keep("rules", JSON.stringify(next)); this.keep("ruled", name); this.keep("last", Date.now());
    return "";
  }

  reasons(recipient, amount, now) {
    const RULES = this.rules(), out = [], say = (rule, text) => out.push({ rule, text });
    if (amount >= RULES.large_amount_paise) say("large_amount", `${rupees(amount)} is at or above the large payout line of ${rupees(RULES.large_amount_paise)}.`);
    const known = this.rows("SELECT 1 AS x FROM payouts WHERE recipient = ? AND (source = 'history' OR status = 'approved' OR status = 'allowed' AND amount >= ?) LIMIT 1", recipient, RULES.new_recipient_paise).length;
    if (!known && amount >= RULES.new_recipient_paise) say("new_recipient", `${recipient} has no trusted payout history here, and ${rupees(amount)} is at or above ${rupees(RULES.new_recipient_paise)}.`);
    const recent = this.rows("SELECT COUNT(*) AS n FROM payouts WHERE created > ?", now - RULES.speed_window_ms)[0].n;
    if (recent + 1 > RULES.speed_count) say("sudden_speed", `This is request ${recent + 1} within 60 seconds. The usual most is ${RULES.speed_count}.`);
    const total = this.rows("SELECT COALESCE(SUM(amount), 0) AS n FROM payouts WHERE created > ? AND status IN ('allowed', 'approved')", now - RULES.total_window_ms)[0].n;
    if (total + amount > RULES.total_paise) say("unusual_total", `This would bring the last 24 hours to ${rupees(total + amount)}, above ${rupees(RULES.total_paise)}.`);
    return out;
  }

  ask(body, key, source, now = Date.now()) {
    const recipient = clean(body?.recipient, 80), amount = body?.amount_paise;
    if (!recipient || typeof amount !== "number" || !Number.isSafeInteger(amount) || amount <= 0 || amount > MAX_PAISE) return { status: 422, detail: "Send recipient, and amount_paise as a whole number of paise above zero." };
    if (typeof key !== "string" || !/^[\x21-\x7e]{8,100}$/.test(key)) return { status: 422, detail: "Send an Idempotency-Key header of 8 to 100 characters, a new one for each payout." };
    const old = this.rows("SELECT * FROM payouts WHERE key = ?", `ask ${key}`)[0];
    if (old) return old.recipient === recipient && old.amount === amount ? { payout: old, again: true } : { status: 409, detail: "This Idempotency-Key was already used for a different payout." };
    if (this.rows("SELECT COUNT(*) AS n FROM payouts WHERE created > ?", now - 60_000)[0].n >= ASKS_A_MINUTE) return { status: 429, detail: "This room takes 60 requests a minute." };
    const why = this.reasons(recipient, amount, now);
    const payout = this.rows("INSERT INTO payouts (key, recipient, amount, source, status, reasons, needs, created, done) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING *", `ask ${key}`, recipient, amount, source,
      why.length ? "paused" : "allowed", JSON.stringify(why), why.some((r) => r.rule === "large_amount") ? 2 : why.length ? 1 : 0, now, why.length ? null : now)[0];
    this.keep("last", now);
    this.sql.exec("DELETE FROM payouts WHERE source != 'history' AND status != 'paused' AND created < ? AND id <= ?", now - RULES.total_window_ms, payout.id - KEEP);
    return { payout };
  }

  // -- people ----------------------------------------------------------------
  answer({ device, name }, id, yes, now = Date.now()) {
    const payout = this.rows("SELECT * FROM payouts WHERE id = ?", Number(id) || 0)[0];
    if (!payout) return "There is no such payout.";
    if (payout.status !== "paused") return `Somebody was faster: this payout is already ${payout.status}.`;
    if (this.rows("SELECT 1 AS x FROM answers WHERE payout = ? AND device = ?", payout.id, device).length) return "You have already said yes. A second person has to agree, on another device.";
    this.sql.exec("INSERT INTO answers VALUES (?, ?, ?, ?, ?)", payout.id, device, name, yes ? 1 : 0, now);
    const agreed = this.rows("SELECT COUNT(*) AS n FROM answers WHERE payout = ? AND yes = 1", payout.id)[0].n;
    if (!yes || agreed >= payout.needs) this.sql.exec("UPDATE payouts SET status = ?, done = ? WHERE id = ?", yes ? "approved" : "rejected", now, payout.id);
    this.keep("last", now);
    return "";
  }

  show(p) {
    return { id: p.id, recipient: p.recipient, amount_paise: p.amount, status: p.status, reasons: JSON.parse(p.reasons), needs: p.needs, source: p.source, created_ms: p.created, done_ms: p.done,
      answers: this.rows("SELECT name, yes, at FROM answers WHERE payout = ? ORDER BY at", p.id).map((a) => ({ name: a.name, yes: !!a.yes, at_ms: a.at })) };
  }

  state(self) {
    const here = this.ctx.getWebSockets().map((s) => s.deserializeAttachment()).filter((a) => a?.device);
    const people = [...new Map(here.map((a) => [a.device, a.name])).entries()].map(([device, name]) => ({ name, you: device === self.device }));
    return { now_ms: Date.now(), people, rules: this.rules(), ruled_by: this.fact("ruled") ?? "", payouts: this.rows("SELECT * FROM payouts WHERE source != 'history' ORDER BY id DESC LIMIT 50").map((p) => ({ ...this.show(p),
      yours: this.rows("SELECT 1 AS x FROM answers WHERE payout = ? AND device = ?", p.id, self.device).length > 0 })) };
  }

  tell() {
    for (const socket of this.ctx.getWebSockets()) {
      const self = socket.deserializeAttachment();
      if (self?.device) try { socket.send(JSON.stringify(this.state(self))); } catch { /* it has just left */ }
    }
  }

  socket(request) {
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") return reply({ detail: "Open this address as a WebSocket." }, 426);
    if (this.ctx.getWebSockets().length >= MOST_SCREENS) return reply({ detail: "This room has 20 open screens, which is the most." }, 429);
    const [theirs, ours] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(ours);
    ours.serializeAttachment({ opened: Date.now() });
    return new Response(null, { status: 101, webSocket: theirs });
  }

  async webSocketMessage(socket, text) {
    let said;
    try { said = JSON.parse(text); } catch { said = null; }
    if (typeof text !== "string" || text.length > 1000 || !said || typeof said !== "object") return socket.close(4000, "This message cannot be read.");
    if (said.do === "ping") return socket.send('{"pong":true}');
    let self = socket.deserializeAttachment();
    const sorry = (problem) => socket.send(JSON.stringify({ problem }));
    if (said.do === "join") {
      if (typeof said.token !== "string" || (await digest(said.token)) !== this.fact("people")) return socket.close(4001, "This link does not open the room.");
      const device = clean(said.device, 40), name = clean(said.name, 40);
      if (device.length < 16 || !name) return socket.close(4000, "A name is missing.");
      socket.serializeAttachment(self = { device, name });
      this.keep("last", Date.now());
      return this.tell();
    }
    if (!self?.device) return socket.close(4001, "Join the room first.");
    if (said.do === "answer") {
      const problem = this.answer(self, said.payout, said.yes === true);
      if (problem) sorry(problem);
      return this.tell();
    }
    if (said.do === "test") {
      const result = this.ask(said, said.key, "Test shop");
      if (result.detail) sorry(result.detail); else if (result.again) sorry("The same request came twice. It was recognised, and not paid twice.");
      return this.tell();
    }
    if (said.do === "rules") {
      const problem = this.setRules(said.rules, self.name);
      if (problem) sorry(problem);
      return this.tell();
    }
    sorry("This is not something the room can do.");
  }

  webSocketClose(socket, code) { try { socket.close(code === 1005 || code === 1006 ? 1000 : code); } catch { /* closed already */ } this.leave(socket); }
  webSocketError(socket) { this.leave(socket); }
  leave(socket) { try { socket.serializeAttachment(null); } catch { /* gone */ } this.tell(); }
}
