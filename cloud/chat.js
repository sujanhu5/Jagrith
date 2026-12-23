/** Everything around the AI model that can be tested without Cloudflare. */
const MAX_MESSAGES = 30, MAX_TEXT = 1200, MAX_ALL = 14_000;

export class Refused extends Error {
  constructor(status, message) { super(message); this.status = status; }
}
const text = (value) => {
  if (typeof value !== "string" || value.length > MAX_TEXT) throw new Refused(422, "A message is missing or too long.");
  return value;
};

/** The conversation in the form the model wants. The page cannot bring its own instructions or tools. */
export function conversation(body, system) {
  const messages = body?.messages;
  if (!Array.isArray(messages) || !messages.length) throw new Refused(422, "There is no message.");
  const recent = messages.slice(-MAX_MESSAGES);
  while (recent.length && recent[0]?.role === "tool") recent.shift(); // its question was cut off
  const out = recent.map((m) => {
    if (m?.role === "user") return { role: "user", content: text(m.content) };
    if (m?.role === "event") return { role: "user", content: `[Message from the shop, not from the customer] ${text(m.content)}` };
    if (m?.role === "tool") return { role: "tool", tool_call_id: text(m.id), content: text(m.content) };
    if (m?.role !== "assistant") throw new Refused(422, "This is not a message.");
    const calls = Array.isArray(m.calls) ? m.calls.slice(0, 4) : [];
    return { role: "assistant", content: text(m.content), ...(calls.length ? { tool_calls: calls.map((c) => ({ id: text(c?.id), type: "function", function: { name: text(c?.name), arguments: text(JSON.stringify(c?.args ?? {})) } })) } : {}) };
  });
  if (JSON.stringify(out).length > MAX_ALL) throw new Refused(413, "This chat is too long. Start again.");
  return [{ role: "system", content: system }, ...out];
}

/** {text, calls}. Models on Workers AI answer in one of two forms. */
export function answer(reply) {
  const message = reply?.choices?.[0]?.message ?? { content: reply?.response, tool_calls: reply?.tool_calls };
  const calls = (Array.isArray(message.tool_calls) ? message.tool_calls : []).map((c, i) => {
    const f = c?.function ?? c ?? {};
    let args = f.arguments ?? {};
    if (typeof args === "string") { try { args = JSON.parse(args); } catch { args = {}; } }
    return { id: String(c?.id ?? `c${i}`), name: String(f.name ?? ""), args: args && typeof args === "object" && !Array.isArray(args) ? args : {} };
  });
  const said = (typeof message.content === "string" ? message.content : "").replace(/<think>[\s\S]*?(<\/think>|$)/g, "").trim();
  return { text: said || (calls.length ? "" : "Sorry, I did not understand that."), calls };
}
