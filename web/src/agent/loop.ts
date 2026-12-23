/** One turn of the agent: think, use a tool, read the answer, think again, until it has something to say. */
import type { Brain, Message, ToolCall } from "./brain";
import { runTool, type Outcome, type Shop } from "./shop";

export interface Step { id: number; call: ToolCall; result: Outcome["result"]; verdict?: Outcome["verdict"]; reasons: string[]; missed: string[] }
const ROUNDS = 6;

export interface Hooks {
  shop: () => Shop; guarded: () => boolean;
  onShop: (shop: Shop) => void; onStep: (step: Omit<Step, "id">) => void; onMessage: (message: Message) => void;
}

export async function turn(brain: Brain, messages: Message[], hooks: Hooks, stop: () => boolean = () => false): Promise<void> {
  const seen = [...messages];
  const add = (m: Message) => { seen.push(m); hooks.onMessage(m); };
  for (let round = 0; round < ROUNDS; round++) {
    const { text, calls } = await brain(seen);
    if (stop()) return;
    add({ role: "assistant", content: text, ...(calls.length ? { calls } : {}) });
    if (!calls.length) return;
    for (const call of calls.slice(0, 4)) {
      const out = runTool(hooks.shop(), call.name, call.args, hooks.guarded());
      hooks.onShop(out.shop);
      hooks.onStep({ call, result: out.result, verdict: out.verdict, reasons: out.reasons ?? [], missed: out.missed ?? [] });
      add({ role: "tool", id: call.id, name: call.name, content: JSON.stringify(out.result) });
    }
    if (calls.length > 4) return add({ role: "assistant", content: "Sorry, I got lost there. Could you say that again?" });
  }
  add({ role: "assistant", content: "Sorry, this is taking me too long. Could you say it in another way?" });
}
