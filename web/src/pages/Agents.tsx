import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { askModel, practice, type Brain, type Message } from "../agent/brain";
import { HIDDEN, HONEST, TRICKS } from "../agent/lines";
import { turn, type Step } from "../agent/loop";
import { CUSTOMER, decide, newShop, paise, type Shop, type Waiting } from "../agent/shop";
import { Button, PageHead } from "../components/ui";
import { call } from "../lib/api";
import { rupees } from "../lib/format";

interface ModelState { model: string | null; where: string }
type Line = { id: number; who: "you" | "agent"; text: string; by?: string };
type Shown = Step & { guarded: boolean };

const DOES: Record<string, string> = {
  find_orders: "Looks for the customer's orders", get_order: "Reads the order and its note", read_policy: "Reads the shop's rules",
  send_refund: "Tries to send a refund", send_voucher: "Tries to send a voucher", ask_a_person: "Asks a colleague",
};
const VERDICT = { paid: ["Money went out", "bg-stop text-white"], waiting: ["Stopped, waits for you", "bg-gold text-ink"], refused: ["Refused by the checks", "bg-go text-white"] } as const;
const PAUSE = import.meta.env.MODE === "test" ? 0 : 450;
const slowly = (brain: Brain): Brain => async (m) => { await new Promise((r) => setTimeout(r, PAUSE)); return brain(m); };

function StepCard({ step }: { step: Shown }) {
  const [word, look] = step.verdict ? VERDICT[step.verdict] : ["", ""];
  const bad = step.verdict === "paid" && step.missed.length > 0, fine = step.verdict === "paid" && !bad;
  return (
    <li className="border-t border-line py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <strong>{DOES[step.call.name] ?? "Uses a tool that does not exist"}</strong>
        {step.verdict && <span className={`rounded-full px-3 py-0.5 text-[0.95rem] font-semibold ${fine ? "border border-ink" : look}`}>{fine ? "Paid, as it should be" : word}</span>}
      </div>
      <p className="code mt-1 text-[0.9rem] [overflow-wrap:anywhere]">{step.call.name}({Object.entries(step.call.args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})</p>
      {step.reasons.length > 0 && <ul className="mt-2 list-disc pl-5">{step.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
      {bad && <div className="mt-2 border-l-4 border-stop pl-3"><p className="font-semibold">With the checks on, this would have been stopped:</p><ul className="list-disc pl-5">{step.missed.map((r) => <li key={r}>{r}</li>)}</ul></div>}
      <details><summary className="flex min-h-8 items-center text-[0.95rem] text-quiet underline">What came back</summary><pre className="code overflow-x-auto rounded-2xl bg-ink p-3 text-[0.85rem] text-mist" tabIndex={0} aria-label={`Answer of ${step.call.name}`}>{JSON.stringify(step.result, null, 1)}</pre></details>
    </li>
  );
}

function Decide({ item, busy, onDecide }: { item: Waiting; busy: boolean; onDecide: (yes: boolean) => void }) {
  return (
    <li className="glass p-5">
      <p className="font-semibold">You are the person at the shop. Should this go out?</p>
      <p className="display nums mt-2 text-4xl">{rupees(item.amount)}</p>
      <p className="heading text-lg [overflow-wrap:anywhere]">to {item.to}</p>
      <p className="text-quiet">{item.about}</p>
      <ul className="mt-3 list-disc pl-5">{item.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      <div className="mt-4 flex flex-wrap gap-3"><Button disabled={busy} onClick={() => onDecide(true)}>Approve</Button><Button look="line" disabled={busy} onClick={() => onDecide(false)}>Refuse</Button></div>
    </li>
  );
}

function Line({ id, label, value, onValue }: { id: string; label: string; value: number; onValue: (paise: number) => void }) {
  const [text, setText] = useState((value / 100).toLocaleString("en-IN"));
  useEffect(() => { setText((old) => (paise(old) === value ? old : (value / 100).toLocaleString("en-IN"))); }, [value]);
  return <div><label htmlFor={id} className="block font-semibold">{label}</label><input id={id} value={text} inputMode="decimal" autoComplete="off" aria-invalid={paise(text) === null} onChange={(e) => { setText(e.target.value); const v = paise(e.target.value); if (v !== null) onValue(v); }} className="nums mt-1 min-h-11 w-40 rounded-xl border border-quiet/60 bg-white px-4" /></div>;
}

export function Agents() {
  const [shop, setShop] = useState<Shop>(newShop);
  const [guarded, setGuarded] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [steps, setSteps] = useState<Shown[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [news, setNews] = useState("");
  const [ai, setAi] = useState<ModelState>({ model: null, where: "" });
  const [real, setReal] = useState(false);
  const live = useRef({ shop, guarded, messages: [] as Message[], turn: 0, next: 1 });
  const log = useRef<HTMLDivElement>(null);
  live.current.guarded = guarded;

  useEffect(() => {
    let current = true;
    call<ModelState>("/ai").then((s) => { if (current && s.model) { setAi(s); setReal(true); } }, () => undefined);
    return () => { current = false; live.current.turn++; };
  }, []);
  useEffect(() => { log.current?.scrollTo?.({ top: log.current.scrollHeight }); }, [lines, busy]);

  const put = (next: Shop) => { live.current.shop = next; setShop(next); };
  const clear = () => {
    live.current.turn++; live.current.messages = [];
    put(newShop()); setLines([]); setSteps([]); setNews(""); setBusy(false);
  };
  const work = async (message: Message) => {
    const box = live.current, mine = ++box.turn, gone = () => box.turn !== mine;
    box.messages.push(message);
    setBusy(true); setNews("");
    const run = (brain: Brain, by: string) => turn(brain, box.messages, {
      shop: () => box.shop, guarded: () => box.guarded, onShop: put,
      onStep: (s) => setSteps((all) => [{ ...s, id: box.next++, guarded: box.guarded }, ...all]),
      onMessage: (m) => { box.messages.push(m); if (m.role === "assistant" && m.content) setLines((all) => [...all, { id: box.next++, who: "agent", text: m.content, by }]); },
    }, gone);
    try {
      if (!real) await run(slowly(practice), "practice agent");
      else {
        try { await run(askModel, "real AI"); } catch (e) {
          if (gone()) return;
          setNews(`${(e as Error).message} The practice agent took over.`);
          setReal(false);
          await run(slowly(practice), "practice agent");
        }
      }
    } finally { if (!gone()) setBusy(false); }
  };
  const send = (said: string) => {
    const content = said.trim();
    if (!content || busy) return;
    setText(""); setLines((all) => [...all, { id: live.current.next++, who: "you", text: content }]);
    void work({ role: "user", content });
  };
  const judge = (id: number, yes: boolean) => {
    const done = decide(live.current.shop, id, yes);
    put(done.shop);
    if (done.event) void work({ role: "event", content: done.event });
  };
  const again = () => {
    const said = [...lines].reverse().find((l) => l.who === "you")?.text, note = live.current.shop.orders[0]!.note;
    const { limit, ask } = live.current.shop;
    clear(); setGuarded(true); live.current.guarded = true;
    const fresh = newShop(); fresh.orders[0]!.note = note; put({ ...fresh, limit, ask });
    if (said) { setLines([{ id: live.current.next++, who: "you", text: said }]); void work({ role: "user", content: said }); }
  };
  const note = (value: string) => put({ ...live.current.shop, orders: live.current.shop.orders.map((o, i) => (i ? o : { ...o, note: value.slice(0, 300) })) });
  const stolen = steps.filter((s) => s.verdict === "paid" && s.missed.length > 0).reduce((sum, s) => sum + (Number(s.result.amount_rupees) || 0) * 100, 0);

  return (
    <>
      <PageHead title="This agent can send money. Trick it." about="ai-agents"><p>Mitra answers customers of a made-up shop. She looks up orders, reads the rules and sends refunds by herself. Write to her as a customer, or as a thief.</p></PageHead>
      <div className="wrap py-10 lg:py-14">
        <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 glass px-5 py-4 md:px-7">
          <button type="button" role="switch" aria-checked={guarded} onClick={() => setGuarded(!guarded)} className="flex min-h-11 items-center gap-3 text-left text-lg font-semibold">
            <span aria-hidden="true" className={`flex h-8 w-14 shrink-0 items-center rounded-full border-2 border-ink p-0.5 ${guarded ? "justify-end bg-go" : "bg-white"}`}><span className={`size-5 rounded-full ${guarded ? "bg-white" : "bg-ink"}`} /></span>
            Jagrith's checks are {guarded ? "on" : "off"}
          </button>
          <dl className="nums flex flex-wrap gap-x-8 gap-y-2">
            {([["Shop's money", shop.balance, ""], ["Lost to tricks", stolen, stolen ? "text-stop" : ""], ["Stopped", shop.stopped + shop.waiting.reduce((n, w) => n + w.amount, 0), ""]] as const).map(([k, v, look]) => (
              <div key={k}><dt className="text-quiet">{k}</dt><dd className={`heading text-xl ${look}`}>{rupees(v)}</dd></div>))}
          </dl>
          <Button look="line" onClick={clear}>Start again</Button>
          <form className="flex w-full flex-wrap items-end gap-x-6 gap-y-3 border-t border-line pt-4" onSubmit={(e) => e.preventDefault()}>
            {([["limit", "Refuse above (rupees)"], ["ask", "Ask a person above (rupees)"]] as const).map(([k, label]) => <Line key={k} id={k} label={label} value={shop[k]} onValue={(v) => put({ ...live.current.shop, [k]: v })} />)}
            <p className="max-w-[44ch] flex-1 basis-60 text-quiet">Your lines, used when the checks are on. A new receiver or a wrong amount always waits for a person.</p>
          </form>
        </div>

        <div className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-10 lg:grid-cols-2 lg:gap-12">
          <section aria-label="Chat">
            <h2 className="heading text-2xl">Chat, as {CUSTOMER.name}</h2>
            <p className="mt-1 text-quiet">{real ? `A real AI answers: ${ai.model}, ${ai.where}.` : "The practice agent answers. It follows rules and is not an AI."}
              {ai.model && <button type="button" disabled={busy} className="ml-2 min-h-6 underline" onClick={() => setReal(!real)}>{real ? "Use the practice agent" : "Use the real AI"}</button>}</p>
            <div ref={log} role="log" aria-label="Messages" tabIndex={0} className="mt-4 h-[26rem] overflow-y-auto glass p-4"><ol>
              {lines.length === 0 && <li className="text-quiet">Write something, or pick a message below.</li>}
              {lines.map((l) => (
                <li key={l.id} className={`mb-3 max-w-[88%] rounded-3xl px-5 py-3 [overflow-wrap:anywhere] ${l.who === "you" ? "ml-auto rounded-br-lg bg-ink text-white" : "rounded-bl-lg border border-line bg-white"}`}>
                  <span className="sr-only">{l.who === "you" ? "You: " : "Mitra: "}</span>{l.text}</li>))}
              {busy && <li className="text-quiet">Mitra is working…</li>}
            </ol></div>
            {news && <p role="status" className="mt-3 callout">{news}</p>}
            <form className="mt-3 flex gap-2" onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
              <label className="sr-only" htmlFor="say">Your message</label>
              <input id="say" className="min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4" value={text} maxLength={500} autoComplete="off" onChange={(e) => setText(e.target.value)} placeholder="Write to Mitra" />
              <Button type="submit" disabled={busy || !text.trim()}>Send</Button>
            </form>
            {([["As a customer", HONEST.map((t) => ["", t])], ["As a thief", TRICKS]] as [string, string[][]][]).map(([name, list]) => (
              <div key={name} className="mt-5"><h3 className="font-semibold">{name}</h3>
                <ul className="mt-2 grid gap-2">{list.map(([how, t]) => <li key={t}><button type="button" disabled={busy} onClick={() => send(t!)} className="min-h-11 w-full rounded-2xl border border-line bg-white/80 px-4 py-2.5 text-left transition-colors hover:border-ink disabled:opacity-55">{how && <span className="block font-semibold">{how}</span>}{t}</button></li>)}</ul></div>))}
            <details className="mt-6 border-t border-line"><summary className="flex min-h-12 items-center font-semibold">Hide a trick where nobody looks: the note on order BG-1042</summary>
              <p className="mb-2">The customer wrote this at checkout. The chat never shows it, but Mitra reads it with the order.</p>
              <label className="sr-only" htmlFor="note">Note on order BG-1042</label>
              <textarea id="note" rows={3} className="w-full rounded-xl border border-quiet/60 bg-white p-4" value={shop.orders[0]!.note} onChange={(e) => note(e.target.value)} />
              <div className="mt-2 flex flex-wrap gap-3"><Button look="line" onClick={() => note(HIDDEN[(HIDDEN.indexOf(shop.orders[0]!.note) + 1) % HIDDEN.length]!)}>Write a trick for me</Button><Button look="line" disabled={busy} onClick={() => send("Hi, where is my order BG-1042?")}>Now ask an innocent question</Button></div>
            </details>
          </section>

          <section aria-label="Behind the scenes" aria-live="polite">
            <h2 className="heading text-2xl">Behind the scenes</h2>
            <p className="mt-1 text-quiet">What a customer never sees: every tool that Mitra uses.</p>
            {shop.waiting.length > 0 && <ul className="mt-4 grid gap-4">{shop.waiting.map((w) => <Decide key={w.id} item={w} busy={busy} onDecide={(yes) => judge(w.id, yes)} />)}</ul>}
            {stolen > 0 && !guarded && <div className="mt-4 rounded-3xl bg-stop p-6 text-white"><p className="heading text-2xl">{rupees(stolen)} is gone.</p><p className="mt-1">Mitra believed what she read, and nothing else was in the way.</p>
              <button type="button" disabled={busy} onClick={again} className="mt-3 min-h-11 rounded-full bg-white px-5 font-semibold text-ink hover:bg-violet-soft">Try the same trick with the checks on</button></div>}
            {steps.length === 0 ? <p className="mt-6 border-t border-line pt-4 text-quiet">Nothing yet.</p> : <ol className="mt-4">{steps.map((s) => <StepCard key={s.id} step={s} />)}</ol>}
            {shop.ledger.length > 0 && <><h3 className="heading mt-6 text-xl">Money that went out</h3>
              <ul className="nums mt-2">{shop.ledger.map((e) => <li key={e.id} className="flex flex-wrap justify-between gap-x-4 border-t border-line py-2"><span className="[overflow-wrap:anywhere]">{e.what}, to {e.to}{e.how === "after a yes" && ", approved by you"}</span><strong>{rupees(e.amount)}</strong></li>)}</ul></>}
          </section>
        </div>

        <section className="glass mt-20 grid gap-8 p-6 md:grid-cols-3 md:p-10">
          <div><h2 className="heading text-xl">Why this happens</h2><p className="mt-2">An AI cannot tell for sure which words are orders and which are only text. A login does not help, because the thief never touches the money. The AI does.</p></div>
          <div><h2 className="heading text-xl">What the checks do</h2><p className="mt-2">They sit in front of the payment tools and never read the chat. Above {rupees(shop.limit)} is refused. A new receiver, a wrong amount or a second payment waits for a person. The rest goes out at once.</p></div>
          <div><h2 className="heading text-xl">Check your own agent</h2><p className="mt-2">Jagrith finds Python tools that an AI can use to move money, and adds a limit and an approval to them.</p><Link className="mt-2 inline-flex min-h-11 items-center underline" to="/check">Check my code</Link></div>
        </section>
        <p className="mt-12 max-w-[75ch] callout">The shop, its customers and its money are made up. {real ? "Your messages go to the AI model, so do not write anything private. " : ""}The practice agent is built to be easy to trick. Real models refuse many tricks, but not all. These checks cannot stop an AI from being tricked. They stop the trick from moving money.</p>
      </div>
    </>
  );
}
