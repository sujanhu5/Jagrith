import { motion, useReducedMotion } from "framer-motion";
import { useRef, useState } from "react";
import { Load, PageHead, Problem } from "../components/ui";
import { call, useApi } from "../lib/api";
import { rupees } from "../lib/format";
import type { PermitLab, PermitTry } from "../lib/types";

function Terms({ title, rows, against }: { title: string; rows: [string, string][]; against?: [string, string][] }) {
  return (
    <div>
      <h3 className="heading text-xl">{title}</h3>
      <dl className="mt-3">
        {rows.map(([name, value], i) => {
          const changed = against !== undefined && against[i]![1] !== value;
          return (
            <div key={name} className="border-t border-line py-3">
              <dt className="text-[0.95rem] text-quiet">{name}{changed && " (changed)"}</dt>
              <dd className={`nums text-lg font-semibold ${changed ? "text-stop" : ""}`}>{value}</dd>
            </div>
          );
        })}
      </dl>
    </div>
  );
}

function Outcome({ data }: { data: PermitTry }) {
  const still = useReducedMotion();
  const rows = (t: PermitTry["sent"]): [string, string][] => [["Payout", t.payout_id], ["Pay to", t.recipient], ["Amount", rupees(t.amount_paise)]];
  return (
    <div>
      {data.payments.map((p, i) => (
        <motion.div key={i} initial={still ? false : { x: 40 }} animate={{ x: 0 }} transition={{ duration: 0.4, delay: i * 0.25, ease: [0.16, 1, 0.3, 1] }}
          className={`mb-2 flex flex-wrap items-baseline gap-x-5 gap-y-1 rounded-2xl px-6 py-4 text-white ${p.paid ? "bg-go" : "bg-stop"}`}>
          <strong className="heading text-2xl">{p.paid ? "Paid" : "Refused"}</strong><span>{p.message}</span>
          {data.payments.length > 1 && <span className="ml-auto">Try {i + 1}</span>}
        </motion.div>
      ))}
      <div className="mt-8 grid gap-10 sm:grid-cols-2">
        <Terms title="What was approved" rows={rows(data.approved)} />
        <Terms title="What was sent" rows={rows(data.sent)} against={rows(data.approved)} />
      </div>
      <p className="mt-4 border-t border-line pt-4">Asked for by {data.approved.requested_by}. Signed in the name of {data.signed_by.join(" and ")}.</p>
      <details className="mt-4 border-t border-line pt-4">
        <summary className="font-semibold">See the signed permit</summary>
        <p className="code mt-3 rounded-2xl bg-ink p-4 break-all text-mist">{data.token}</p>
        <p className="mt-3 max-w-[64ch] text-quiet">Made just now with Ed25519 signatures. The first part is the payout, the rest are signatures. The payout service holds public keys only, so it can check a permit but never make one.</p>
      </details>
    </div>
  );
}

function Lab({ lab }: { lab: PermitLab }) {
  const [data, setData] = useState<PermitTry | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const turn = useRef(0);
  const answer = useRef<HTMLDivElement>(null);
  const run = async (id: string) => {
    const mine = ++turn.current;
    setBusy(id); setError("");
    try {
      const next = await call<PermitTry>("/permits/try", { attempt_id: id });
      if (mine === turn.current) {
        setData(next);
        // On a phone the answer is above the list, so bring it into view.
        if (!window.matchMedia("(min-width: 1024px)").matches) answer.current?.scrollIntoView?.({ block: "start" });
      }
    } catch (e) {
      if (mine === turn.current) { setData(null); setError((e as Error).message); }
    }
    if (mine === turn.current) setBusy("");
  };
  const group = (title: string, cheat: boolean) => (
    <section className="mb-10">
      <h2 className="heading text-2xl">{title}</h2>
      <div className="mt-4">
        {lab.attempts.filter((a) => a.cheat === cheat).map((a) => (
          <button key={a.id} type="button" onClick={() => run(a.id)} aria-pressed={data?.id === a.id}
            className={`block min-h-14 w-full rounded-2xl border-l-4 py-3 pl-4 text-left transition-colors ${data?.id === a.id ? "border-l-violet bg-white shadow-glass" : "border-l-transparent hover:bg-sheet"}`}>
            <span className="block font-semibold">{a.title}</span>
            <span className="block text-[0.95rem] text-quiet">{busy === a.id ? "Trying…" : a.detail}</span>
          </button>
        ))}
      </div>
    </section>
  );
  return (
    <div className="wrap grid grid-cols-[minmax(0,1fr)] gap-10 py-12 lg:grid-cols-[24rem_minmax(0,1fr)] lg:gap-16 lg:py-16">
      <div>{group("Try to cheat", true)}{group("Or be honest", false)}</div>
      <div ref={answer} aria-live="polite" className="min-w-0 scroll-mt-20 max-lg:order-first">
        {error && <Problem message={error} />}
        {data ? <Outcome key={data.id + data.token} data={data} /> : !error && (
          <div className="glass p-5 md:p-7">
            <p className="display max-w-[16ch] text-4xl md:text-5xl">Pick a trick and see if money moves</p>
            <p className="mt-5 max-w-[56ch] text-lg">An ordinary approval is a row that says "approved". Anyone who reaches the payout service can use it for something else. A permit names the payout, the person and the amount, and the approver signs it. From {rupees(lab.two_people_from_paise)}, two people must sign.</p>
          </div>
        )}
      </div>
    </div>
  );
}

export function Permits() {
  const { loaded, reload } = useApi<PermitLab>("/permits");
  return (
    <>
      <PageHead title="A yes that works once, for one payout." about="permits">
        <p>The scan stops unsafe routes before they ship. Permits are for the day one slips through: a payout service that checks permits pays only with a signed approval for that exact payment, even when the door is open.</p>
      </PageHead>
      {loaded.state === "ready" ? <Lab lab={loaded.data} />
        : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the permit lab">{() => null}</Load></div>}
    </>
  );
}
