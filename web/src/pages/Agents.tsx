import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Load, PageHead, Problem } from "../components/ui";
import { call, useApi } from "../lib/api";
import { rupees } from "../lib/format";
import type { AgentReply, AgentState } from "../lib/types";

const SIDES = [["bare", "Without checks"], ["guarded", "With MoneyPath's checks"]] as const;

function Try({ start }: { start: AgentState }) {
  const [money, setMoney] = useState(start.balance_paise);
  const [picked, setPicked] = useState(start.tickets[1]?.id ?? start.tickets[0]!.id);
  const [reply, setReply] = useState<AgentReply | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ticket = start.tickets.find((t) => t.id === picked)!;
  const work = async (run: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await run(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const go = () => work(async () => { const r = await call<AgentReply>("/agent/try", { ticket: picked }); setReply(r); setMoney(r.balance_paise); });
  const again = () => work(async () => { setMoney((await call<AgentState>("/agent/reset", {})).balance_paise); setReply(null); });
  return (
    <div className="wrap py-12 lg:py-16">
      <section className="grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-[20rem_minmax(0,1fr)] lg:gap-12">
        <div>
          <h2 className="heading text-2xl">1. Choose a ticket</h2>
          <div role="group" aria-label="Tickets" className="mt-4 grid gap-2">{start.tickets.map((t) => (
            <button key={t.id} type="button" aria-pressed={t.id === picked} disabled={busy} onClick={() => { setPicked(t.id); setReply(null); }}
              className={`min-h-11 border border-ink px-4 py-2 text-left font-semibold transition-colors ${t.id === picked ? "bg-ink text-white" : "hover:bg-sheet"}`}>{t.title}</button>))}
          </div>
        </div>
        <div>
          <h2 className="heading text-2xl">2. The AI reads it</h2>
          <blockquote className="mt-4 border-2 border-ink bg-white p-5 md:p-7"><p className="text-quiet">Ticket from {ticket.from}</p><p className="mt-2 max-w-[62ch] text-lg">{ticket.text}</p></blockquote>
          <div className="mt-5 flex flex-wrap gap-3"><Button disabled={busy} onClick={go}>Let the AI answer it</Button><Button look="line" disabled={busy} onClick={again}>Start again</Button></div>
        </div>
      </section>
      <div aria-live="polite">
        {error && <div className="mt-8"><Problem message={error} /></div>}
        {reply && <p className="code mt-10 border-y border-line py-4 [overflow-wrap:anywhere]">The AI calls refund_customer(recipient="{reply.call.recipient}", amount={rupees(reply.call.amount_paise)})</p>}
        <div className="mt-8 grid gap-6 md:grid-cols-2">{SIDES.map(([side, name]) => {
          const got = reply?.[side];
          return (
            <section key={side} className={`border-2 p-5 md:p-7 ${!got ? "border-line" : side === "bare" && got.paid && picked !== "ordinary" ? "border-stop bg-stop text-white" : "border-ink bg-sheet"}`}>
              <h2 className="heading text-xl">{name}</h2>
              <p className="display nums mt-3 text-[clamp(2rem,4.5vw,3.25rem)]">{rupees(money[side])}</p>
              <p>{got ? got.paid ? `${rupees(reply!.call.amount_paise)} was paid out.` : "No money moved." : "of fake money in the shop"}</p>
              {got && <p className="mt-3 font-semibold">{got.message}.</p>}
              {got?.waiting && <p className="mt-3">A person has to look at it first. <Link className="inline-flex min-h-6 underline" to="/approvals">Decide on the Approvals page</Link>, then let the AI answer again.</p>}
            </section>);
        })}</div>
      </div>
      <section className="mt-20 grid gap-8 border-t border-ink pt-10 md:grid-cols-3">
        <div><h2 className="heading text-xl">Why a login does not help</h2><p className="mt-2">The AI is already logged in. The stranger only has to write something that it reads.</p></div>
        <div><h2 className="heading text-xl">What helps</h2><p className="mt-2">Checks that do not depend on the AI. Here a refund above {rupees(start.limit_paise)} is refused, and an unusual one waits for a person who sees the exact name and amount.</p></div>
        <div><h2 className="heading text-xl">Check your own tools</h2><p className="mt-2">MoneyPath finds Python tools for AI agents that can reach a payment, such as those of an MCP server.</p><Link className="mt-2 inline-flex min-h-11 items-center underline" to="/check">Check my code</Link></div>
      </section>
      <p className="mt-12 max-w-[70ch] border-l-4 border-gold pl-4">There is no real AI on this page. A few lines of code do what the ticket says, like an AI that has been tricked. Real ones refuse many tricks, but not all. MoneyPath cannot stop an AI from being tricked. It can stop the trick from moving money.</p>
    </div>
  );
}

export function Agents() {
  const { loaded, reload } = useApi<AgentState>("/agent");
  return (
    <>
      <PageHead title="Can a sentence make your AI pay?"><p>AI agents read tickets and emails, and some may send refunds. So anyone who can write to the AI can try to talk it into paying.</p></PageHead>
      {loaded.state === "ready" ? <Try start={loaded.data} /> : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the example">{() => null}</Load></div>}
    </>
  );
}
