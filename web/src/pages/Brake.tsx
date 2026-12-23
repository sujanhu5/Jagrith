import { AnimatePresence, motion } from "framer-motion";
import { useRef, useState, type FormEvent } from "react";
import { LiveRoom } from "../components/LiveRoom";
import { HOSTED } from "../hosted/server";
import { Button, Load, PageHead, Problem } from "../components/ui";
import { call, useApi } from "../lib/api";
import { rupees, toPaise } from "../lib/format";
import type { BrakeState, Payout } from "../lib/types";

const key = () => crypto.randomUUID();
const send = (recipient: string, amount_paise: number, idempotency = key()) =>
  call<Payout>("/brake/payouts", { recipient, amount_paise }, { "Idempotency-Key": idempotency });

const TRIALS: { name: string; detail: string; run: () => Promise<Payout[]> }[] = [
  { name: "Everyday payout", detail: "₹1,800 to a known recipient", run: async () => [await send("Asha Traders", 180_000)] },
  { name: "Large payout", detail: "₹32,000 to a known recipient", run: async () => [await send("Meera Logistics", 3_200_000)] },
  { name: "Unknown recipient", detail: "₹9,000 to someone new", run: async () => [await send("Quick Cash Desk", 900_000)] },
  { name: "Sudden burst", detail: "8 payouts at the same moment", run: () => Promise.all(Array.from({ length: 8 }, () => send("Kiran Print House", 120_000))) },
  { name: "Same request twice", detail: "One key, sent two times together", run: () => { const k = key(); return Promise.all([send("Asha Traders", 50_000, k), send("Asha Traders", 50_000, k)]); } },
];
const LOOK = { allowed: "bg-go text-white", approved: "bg-go text-white", paused: "bg-gold text-ink", rejected: "bg-stop text-white" };
const WORD = { allowed: "Allowed", approved: "Approved by a person", paused: "Paused for a person", rejected: "Rejected by a person" };

function Panel({ state, onState }: { state: BrakeState; onState: (s: BrakeState) => void }) {
  const [recipient, setRecipient] = useState("Asha Traders");
  const [amount, setAmount] = useState("2,500");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [news, setNews] = useState("");
  const lock = useRef(false);
  const paise = toPaise(amount);
  const { rules } = state;

  const run = async (work: () => Promise<string>) => {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError("");
    try { setNews(await work()); } catch (e) { setNews(""); setError((e as Error).message); }
    try { onState(await call<BrakeState>("/brake")); } catch (e) { setError((e as Error).message); }
    lock.current = false; setBusy(false);
  };
  const describe = (sent: Payout[]) => {
    const repeats = sent.filter((p) => p.replayed).length;
    const fresh = sent.filter((p) => !p.replayed);
    const paused = fresh.filter((p) => p.decision === "pause").length;
    return `${fresh.length - paused} allowed, ${paused} paused${repeats ? `, ${repeats} recognised as a repeat and not paid twice` : ""}.`;
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (paise === null || !recipient.trim()) return;
    void run(async () => describe([await send(recipient.trim(), paise)]));
  };
  const review = (p: Payout, approve: boolean) => run(async () => {
    const done = await call<Payout>(`/brake/payouts/${p.id}/review`, { reviewer: "Demo reviewer", approve });
    return `${rupees(p.amount_paise)} to ${p.recipient} was ${done.status}.`;
  });

  return (
    <div className="wrap grid grid-cols-[minmax(0,1fr)] gap-12 py-12 lg:grid-cols-[24rem_minmax(0,1fr)] lg:gap-16 lg:py-16">
      <div>
        <h2 className="heading text-2xl">Try a pattern</h2>
        <div className="mt-4">
          {TRIALS.map((t) => (
            <button key={t.name} type="button" disabled={busy} onClick={() => run(async () => describe(await t.run()))}
              className="group flex min-h-14 w-full items-center justify-between gap-4 rounded-2xl px-4 py-3 text-left transition-colors hover:bg-white disabled:opacity-60">
              <span><span className="block font-semibold">{t.name}</span><span className="text-[0.95rem] text-quiet">{t.detail}</span></span>
              <span aria-hidden="true" className="pr-2 font-semibold transition-transform group-hover:translate-x-1">Send</span>
            </button>
          ))}
        </div>
        <form onSubmit={submit} className="glass mt-8 p-5 md:p-7">
          <h2 className="heading text-2xl">Or write your own</h2>
          <label className="mt-4 block font-semibold" htmlFor="to">Recipient</label>
          <input id="to" list="known" value={recipient} onChange={(e) => setRecipient(e.target.value)} maxLength={80} required className="mt-1 min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4" />
          <datalist id="known">{[...new Set(state.payouts.filter((p) => p.is_history).map((p) => p.recipient))].map((n) => <option key={n} value={n} />)}</datalist>
          <label className="mt-4 block font-semibold" htmlFor="amount">Amount in rupees</label>
          <input id="amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required aria-invalid={paise === null} aria-describedby="amount-help" className="nums mt-1 min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4" />
          <p id="amount-help" className={`mt-1 text-[0.95rem] ${paise === null ? "text-stop" : "text-quiet"}`}>
            {paise === null ? "Enter an amount above zero, like 2,500 or 2,500.50." : `Sent and stored as ${paise.toLocaleString("en-IN")} paise.`}</p>
          <Button type="submit" className="mt-4 w-full" disabled={busy || paise === null || !recipient.trim()}>{busy ? "Sending…" : "Send fake payout"}</Button>
        </form>
      </div>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <h2 className="heading text-2xl">Decisions</h2>
          <Button look="line" disabled={busy} onClick={() => run(async () => { await call("/brake/reset", {}); return "The demo account starts again."; })}>Start again</Button>
        </div>
        <p role="status" className="min-h-8 pt-2">{news}</p>
        {error && <Problem message={error} />}
        {state.payouts.length === 0 && <p className="border-t border-line py-6">No payouts yet. Send one to see a decision.</p>}
        <ul>
          <AnimatePresence initial={false}>
            {state.payouts.map((p) => (
              <motion.li key={p.id} layout initial={{ x: 28 }} animate={{ x: 0 }} transition={{ duration: 0.35 }} className="border-t border-line py-4">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
                  <p><strong className="heading nums text-xl">{rupees(p.amount_paise)}</strong> to {p.recipient}</p>
                  {p.is_history ? <span className="text-quiet">Earlier history</span> : <span className={`px-2.5 py-1 text-[0.95rem] font-semibold ${LOOK[p.status]}`}>{WORD[p.status]}</span>}
                </div>
                {p.reasons.length > 0 && <ul className="mt-2 max-w-[68ch] list-disc pl-5 text-quiet">{p.reasons.map((r) => <li key={r.rule}>{r.text}</li>)}</ul>}
                {p.status === "paused" && (
                  <div className="mt-3 flex gap-3">
                    <Button disabled={busy} onClick={() => review(p, true)} aria-label={`Approve ${rupees(p.amount_paise)} to ${p.recipient}`}>Approve</Button>
                    <Button look="line" disabled={busy} onClick={() => review(p, false)} aria-label={`Reject ${rupees(p.amount_paise)} to ${p.recipient}`}>Reject</Button>
                  </div>
                )}
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
        <section className="stage on-ink mt-12 p-6 md:p-8">
          <h2 className="heading text-2xl">The rules, in full</h2>
          <dl className="mt-4 text-mist">
            {[["Large amount", `${rupees(rules.large_amount_paise)} or more`],
              ["New recipient", `${rupees(rules.new_recipient_paise)} or more to someone without trusted history`],
              ["Sudden speed", `More than ${rules.speed_count} requests in ${rules.speed_window_ms / 1000} seconds`],
              ["Unusual total", `More than ${rupees(rules.total_paise)} in ${rules.total_window_ms / 3_600_000} hours`]].map(([k, v]) => (
                <div key={k} className="grid border-t border-ink-line py-3 sm:grid-cols-[11rem_1fr]"><dt className="font-semibold text-white">{k}</dt><dd>{v}</dd></div>
            ))}
          </dl>
          <p className="mt-3 text-mist">A small test payment does not make a recipient trusted.</p>
        </section>
      </div>
    </div>
  );
}

export const Brake = HOSTED ? Live : Local;

function Live() {
  return (
    <>
      <PageHead title="One room, every phone, the same second." about="payout-brake">
        <p>The brake stops payments that look like a thief. Here a real app can ask it over the internet, and people decide together, live.</p>
      </PageHead>
      <LiveRoom />
    </>
  );
}

function Local() {
  const { loaded, reload, replace } = useApi<BrakeState>("/brake");
  return (
    <>
      <PageHead title="A stolen login still has to get past the brake." about="payout-brake">
        <p>Here the route is approved and the login is real, but the person may not be. Four fixed rules decide: allow, or pause and ask a human. All payouts are fake.</p>
      </PageHead>
      {loaded.state === "ready" ? <Panel state={loaded.data} onState={replace} />
        : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the payout brake">{() => null}</Load></div>}
    </>
  );
}
