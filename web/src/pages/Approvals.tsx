import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button, Load, PageHead, Patch, Problem } from "../components/ui";
import { call, useApi } from "../lib/api";
import { rupees } from "../lib/format";
import type { DeskPayment, DeskState, ShopReply } from "../lib/types";

const field = "min-h-11 w-full border border-quiet bg-white px-3";
const TRIES = [
  { name: "Everyday payment", detail: "₹1,800 to a known name", recipient: "Asha Traders", amount_paise: 180_000 },
  { name: "Somebody new", detail: "₹9,000 to an unknown name", recipient: "Quick Cash Desk", amount_paise: 900_000 },
  { name: "A lot of money", detail: "₹32,000, needs two people", recipient: "Meera Logistics", amount_paise: 3_200_000 },
];
const WORD: Record<DeskPayment["state"], [string, string]> = {
  waiting: ["Waiting", "text-ink"], approved: ["Approved, not used yet", "text-go"], sent: ["Paid", "text-go"], rejected: ["Refused", "text-stop"], expired: ["Ran out of time", "text-quiet"],
};
type Send = (path: string, body: unknown, done: (reply: unknown) => string) => Promise<boolean>;

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <div><label className="mb-1 block font-semibold" htmlFor={id}>{label}</label>{children}</div>;
}

function People({ people, busy, send }: { people: string[]; busy: boolean; send: Send }) {
  const [f, setF] = useState({ name: "", pin: "", by: "", by_pin: "" });
  const first = people.length === 0;
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (await send("/desk/people", first ? { name: f.name, pin: f.pin } : { ...f, by: f.by || people[0] }, () => `${f.name.trim()} can now approve payments.`)) setF({ name: "", pin: "", by: "", by_pin: "" });
  };
  return (
    <form onSubmit={submit} className="grid gap-3" autoComplete="off">
      <Field id="p-name" label={first ? "Your name" : "New person's name"}><input id="p-name" className={field} value={f.name} onChange={set("name")} maxLength={80} /></Field>
      <Field id="p-pin" label={first ? "Choose a PIN, 6 characters or more" : "Their PIN, 6 characters or more"}><input id="p-pin" type="password" autoComplete="new-password" className={field} value={f.pin} onChange={set("pin")} /></Field>
      {!first && <Me people={people} name={f.by || people[0]!} pin={f.by_pin} onName={(by) => setF({ ...f, by })} onPin={(by_pin) => setF({ ...f, by_pin })} id="p" />}
      <Button type="submit" disabled={busy || !f.name.trim() || f.pin.length < 6 || (!first && !f.by_pin)}>{first ? "Start approving" : "Add this person"}</Button>
    </form>
  );
}

function Me({ people, name, pin, onName, onPin, id }: { people: string[]; name: string; pin: string; onName: (n: string) => void; onPin: (p: string) => void; id: string }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field id={`${id}-me`} label="You are"><select id={`${id}-me`} className={field} value={name} onChange={(e) => onName(e.target.value)}>{people.map((p) => <option key={p}>{p}</option>)}</select></Field>
      <Field id={`${id}-mypin`} label="Your PIN"><input id={`${id}-mypin`} type="password" autoComplete="off" className={field} value={pin} onChange={(e) => onPin(e.target.value)} /></Field>
    </div>
  );
}

function Waiting({ p, people, busy, send }: { p: DeskPayment; people: string[]; busy: boolean; send: Send }) {
  const free = people.filter((n) => !p.approved_by.includes(n));
  const [who, setWho] = useState("");
  const [pin, setPin] = useState("");
  const me = free.includes(who) ? who : free[0] ?? "";
  const decide = async (approve: boolean) => {
    const done = await send(`/desk/payments/${p.id}`, { name: me, pin, approve }, (r) => {
      const now = r as DeskPayment;
      return now.state === "waiting" ? `One yes for payment ${p.id}. A second person has to look at it too.` : now.state === "approved" ? `Payment ${p.id} is approved. It goes through when the app sends it again.` : `Payment ${p.id} is refused.`;
    });
    if (done) setPin("");
  };
  return (
    <li className="border-2 border-ink bg-white">
      <div className="grid gap-x-8 gap-y-4 p-5 md:grid-cols-[1fr_auto] md:p-7">
        <div>
          <p className="display nums text-[clamp(2.2rem,5vw,3.5rem)]">{p.amount_paise === null ? "Amount not clear" : rupees(p.amount_paise)}</p>
          <p className="heading mt-1 text-xl [overflow-wrap:anywhere]">to {p.who ?? "somebody the request does not name clearly"}</p>
          <p className="mt-2 text-quiet [overflow-wrap:anywhere]">Payment {p.id} from {p.app}. <span className="code">{p.request}</span></p>
        </div>
        {p.needed > 1 && <p className="self-start bg-gold px-3 py-2 font-semibold">{p.approved_by.length} of {p.needed} people</p>}
      </div>
      <div className="border-t border-line bg-sheet px-5 py-4 md:px-7">
        {p.reasons.length > 0 && <><p className="font-semibold">Why a person should look</p><ul className="mt-1 list-disc pl-5">{p.reasons.map((r) => <li key={r}>{r}</li>)}</ul></>}
        {p.reasons.length === 0 && <p>Nothing unusual. This app asks a person for every payment.</p>}
        <details className="mt-2"><summary className="flex min-h-11 items-center font-semibold">Everything the app sent</summary>
          <dl>{Object.entries(p.fields).map(([k, v]) => <div key={k} className="grid grid-cols-[10rem_1fr] gap-3 border-t border-line py-2"><dt className="code text-quiet [overflow-wrap:anywhere]">{k}</dt><dd className="[overflow-wrap:anywhere]">{v}</dd></div>)}</dl></details>
        {p.approved_by.length > 0 && <p className="mt-2">Yes from {p.approved_by.join(", ")}.</p>}
      </div>
      <div className="grid gap-4 border-t border-line p-5 md:p-7">
        {free.length > 0 ? <>
          <Me people={free} name={me} pin={pin} onName={setWho} onPin={setPin} id={`d${p.id}`} />
          <div className="flex flex-wrap gap-3"><Button disabled={busy || !pin} onClick={() => decide(true)}>Approve this payment</Button><Button look="line" disabled={busy || !pin} onClick={() => decide(false)}>Refuse</Button></div>
        </> : <p>{people.length ? "A second person has to approve this. Add one below." : "Add yourself first, and then you can decide."}</p>}
      </div>
    </li>
  );
}

function Connect({ people, busy, send }: { people: string[]; busy: boolean; send: Send }) {
  const [f, setF] = useState({ name: "", unit: "paise", mode: "unusual", by: "", by_pin: "" });
  const [made, setMade] = useState<{ id: string; key: string; name: string } | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    await send("/desk/apps", { ...f, by: f.by || people[0] }, (r) => { setMade(r as typeof made); return `${f.name.trim()} is connected.`; });
    setF({ ...f, by_pin: "" });
  };
  if (made) {
    return <div><p className="mb-3">Set these where <strong>{made.name}</strong> runs. <strong>The key is shown only now.</strong></p>
      <Patch text={`MONEYPATH_DESK=${window.location.host}\nMONEYPATH_DESK_APP=${made.id}\nMONEYPATH_APPROVAL_KEY=${made.key}`} />
      <Button look="line" className="mt-3" onClick={() => { setMade(null); setF({ ...f, name: "" }); }}>Done, I saved it</Button></div>;
  }
  return (
    <form onSubmit={submit} className="grid gap-3" autoComplete="off">
      <p>First let <Link to="/check" className="underline">Check my code</Link> add its checks to the app. They then ask here before money moves.</p>
      <Field id="a-name" label="Name of the app"><input id="a-name" className={field} value={f.name} maxLength={80} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field id="a-unit" label="Amounts are in"><select id="a-unit" className={field} value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })}><option value="paise">paise</option><option value="rupees">rupees</option></select></Field>
        <Field id="a-mode" label="Ask a person"><select id="a-mode" className={field} value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}><option value="unusual">for unusual payments</option><option value="always">for every payment</option></select></Field>
      </div>
      <Me people={people} name={f.by || people[0]!} pin={f.by_pin} onName={(by) => setF({ ...f, by })} onPin={(by_pin) => setF({ ...f, by_pin })} id="a" />
      <Button type="submit" disabled={busy || !f.name.trim() || !f.by_pin}>Connect this app</Button>
    </form>
  );
}

function Desk({ start }: { start: DeskState }) {
  const [state, setState] = useState(start);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [news, setNews] = useState("");
  const load = () => call<DeskState>("/desk").then(setState);
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) void load().catch(() => undefined); }, 4000);
    return () => clearInterval(timer);
  }, []);
  const send: Send = async (path, body, done) => {
    setBusy(true); setError(""); setNews("");
    try {
      setNews(done(await call(path, body)));
      await load();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const pay = (recipient: string, amount_paise: number) => send("/desk/try", { recipient, amount_paise }, (r) => {
    const reply = r as ShopReply;
    return reply.paid ? `Paid. ${rupees(amount_paise)} went to ${recipient}.` : `Not paid. ${reply.message}.`;
  });
  const { people, waiting } = state;
  return (
    <div className="wrap py-12 lg:py-16">
      <div aria-live="polite" className="min-h-14">{news && <p className="border-l-8 border-gold bg-sheet p-4 text-lg">{news}</p>}{error && <Problem message={error} />}</div>
      <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-12 lg:grid-cols-[minmax(0,1fr)_24rem] lg:gap-16">
        <section>
          <h2 className="heading text-3xl">{waiting.length === 0 ? "Nothing is waiting" : `Waiting for a person (${waiting.length})`}</h2>
          {people.length === 0 && <div className="mt-6 border-t-4 border-gold bg-sheet p-5 md:p-7"><h3 className="heading mb-4 text-xl">Set up the desk</h3><People people={people} busy={busy} send={send} /></div>}
          {waiting.length === 0 && people.length > 0 && <p className="mt-3 max-w-[60ch] text-lg text-quiet">Send a test payment. An everyday one goes through at once. An unusual one stops here.</p>}
          <ul className="mt-6 grid gap-6">{waiting.map((p) => <Waiting key={p.id} p={p} people={people} busy={busy} send={send} />)}</ul>
          {state.done.length > 0 && <><h2 className="heading mt-14 text-2xl">Decided</h2>
            <ul className="mt-4">{state.done.map((p) => {
              const [word, look] = WORD[p.state];
              return (
                <li key={p.id} className="grid gap-x-6 gap-y-1 border-t border-line py-3 md:grid-cols-[3rem_1fr_13rem]">
                  <span className="nums text-quiet">{p.id}</span>
                  <span className="[overflow-wrap:anywhere]"><strong className="nums">{p.amount_paise === null ? "Unclear amount" : rupees(p.amount_paise)}</strong> to {p.who ?? "unclear"} <span className="text-quiet">({p.app})</span></span>
                  <span><strong className={look}>{word}</strong><span className="block text-[0.95rem] text-quiet">{p.by_rule ? "Ordinary, signed by the rules" : p.refused_by.length ? `Refused by ${p.refused_by.join(", ")}` : p.approved_by.length ? `Yes from ${p.approved_by.join(", ")}` : ""}</span></span>
                  {p.state === "approved" && p.app === state.test_shop && p.who && p.amount_paise !== null && <span className="md:col-start-2"><Button look="gold" className="hover:bg-ink hover:text-white" disabled={busy} onClick={() => pay(p.who!, p.amount_paise!)}>Send it again, as the shop would</Button></span>}
                </li>);
            })}</ul></>}
        </section>
        <div className="grid content-start gap-12">
          <section className="border-t-4 border-ink pt-5"><h2 className="heading text-2xl">Send a test payment</h2>
            <p className="mt-2 mb-4 text-quiet">From a made-up shop, protected by the same file that a fix adds. It holds <strong className="nums">{rupees(state.test_balance_paise)}</strong> of fake money.</p>
            <div className="grid gap-2">{TRIES.map((t) => (
              <button key={t.name} type="button" disabled={busy} onClick={() => pay(t.recipient, t.amount_paise)} className="min-h-11 border border-ink px-4 py-2 text-left transition-colors hover:bg-ink hover:text-white disabled:opacity-55"><strong className="block">{t.name}</strong><span className="nums text-[0.95rem]">{t.detail}</span></button>))}</div>
          </section>
          {people.length > 0 && <details className="border-t-4 border-ink pt-3"><summary className="heading flex min-h-11 items-center text-xl">Connect an app ({state.apps.filter((a) => a.name !== state.test_shop && a.name !== state.test_agent).length} connected)</summary><div className="pt-3">
            {state.apps.filter((a) => a.name !== state.test_shop && a.name !== state.test_agent).map((a) => <p key={a.id} className="border-t border-line py-2"><strong>{a.name}</strong> asks {a.mode === "always" ? "for every payment" : "for unusual payments"}, in {a.unit}</p>)}
            <div className="mt-3"><Connect people={people} busy={busy} send={send} /></div></div></details>}
          {people.length > 0 && <details className="border-t-4 border-ink pt-3" open={people.length === 1 && waiting.some((w) => w.needed > 1)}><summary className="heading flex min-h-11 items-center text-xl">People ({people.length})</summary><div className="pt-3"><p className="mb-3">{people.join(", ")}. Payments of {rupees(state.two_people_from_paise)} or more need two.</p><People people={people} busy={busy} send={send} /></div></details>}
          <details className="border-t-4 border-ink pt-3"><summary className="heading flex min-h-11 items-center text-xl">Log: {state.log_intact ? "sealed, nothing changed" : "somebody changed it"}</summary>
            <ol className="pt-2">{state.log.map((l) => <li key={l.id} className="border-t border-line py-2 text-[0.95rem]"><span className="block">{l.id}. {l.what}{typeof l.payment === "number" && `, payment ${l.payment}`}{typeof l.by === "string" && `, by ${l.by}`}</span><span className="code text-quiet">{l.seal}</span></li>)}</ol></details>
        </div>
      </div>
      <section className="mt-20 grid gap-8 border-t border-ink pt-10 md:grid-cols-3">
        {[["1. The rules look first", "Is it a large amount, a new name, or many payments at once? Ordinary payments get a signed yes in a moment.", "/payout-brake", "Try the rules alone"],
          ["2. A person decides the rest", "They see who gets how much, and why it stands out. From " + rupees(state.two_people_from_paise) + " it takes two people.", "", ""],
          ["3. The yes fits one payment", "Change the amount or the name, or send it twice, and it is worthless.", "/permits", "Try to cheat a signed yes"]].map(([title, text, to, link]) => (
            <div key={title}><h2 className="heading text-xl">{title}</h2><p className="mt-2">{text}</p>{to && <Link to={to} className="mt-2 inline-flex min-h-11 items-center underline">{link}</Link>}</div>))}
      </section>
    </div>
  );
}

export function Approvals() {
  const { loaded, reload } = useApi<DeskState>("/desk");
  return (
    <>
      <PageHead title="Who said yes to this payment?"><p>Apps that MoneyPath has fixed ask here before money moves. Ordinary payments pass at once. Unusual ones wait for you.</p></PageHead>
      {loaded.state === "ready" ? <Desk start={loaded.data} /> : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the approval desk">{() => null}</Load></div>}
    </>
  );
}
