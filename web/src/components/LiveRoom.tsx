import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState, type FormEvent } from "react";
import { invited, inviteLink, newKey, openRoom, savedPass, savePass, useRoom, type LivePayout, type Pass } from "../lib/live";
import { rupees } from "../lib/format";
import { ago, useNow } from "../lib/time";
import { Button, Problem } from "./ui";

const LOOK = { allowed: "bg-go text-white", approved: "bg-go text-white", paused: "bg-gold text-ink", rejected: "bg-stop text-white" };
const WORD = { allowed: "Allowed", approved: "Approved", paused: "Waiting for a person", rejected: "Rejected" };
const TESTS: [string, string, [string, number, number]][] = [
  ["Everyday payout", "₹1,800 to a known name", ["Asha Traders", 180_000, 1]], ["Someone new", "₹9,000 to a new name", ["Quick Cash Desk", 900_000, 1]],
  ["Large payout", "₹32,000, needs two people", ["Meera Logistics", 3_200_000, 1]], ["A thief in a hurry", "8 payouts at the same moment", ["Kiran Print House", 120_000, 8]]];

function Copy({ text, label }: { text: string; label: string }) {
  const [said, setSaid] = useState("");
  useEffect(() => { if (!said) return; const t = setTimeout(() => setSaid(""), 2500); return () => clearTimeout(t); }, [said]);
  return <Button look="line" onClick={() => navigator.clipboard.writeText(text).then(() => setSaid("Copied"), () => setSaid("Select and copy it"))}><span aria-live="polite">{said || label}</span></Button>;
}

const snippets = (address: string, key: string) => ({
  PowerShell: `Invoke-RestMethod -Method Post -Uri "${address}" -Headers @{ Authorization = "Bearer ${key}"; "Idempotency-Key" = "$([guid]::NewGuid())" } -ContentType "application/json" -Body '{"recipient":"Quick Cash Desk","amount_paise":900000}'`,
  curl: `curl -X POST "${address}" \\\n  -H "Authorization: Bearer ${key}" \\\n  -H "Idempotency-Key: $(date +%s%N)" \\\n  -H "Content-Type: application/json" \\\n  -d '{"recipient":"Quick Cash Desk","amount_paise":900000}'`,
  Python: `import json, time, urllib.request, uuid

ROOM, KEY = "${address}", "${key}"

def ask(path="", body=None):
    request = urllib.request.Request(ROOM + path, method="POST" if body else "GET", data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {KEY}", "Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json", "User-Agent": "my-app"})
    return json.load(urllib.request.urlopen(request, timeout=20))

def may_pay(recipient, amount_paise):
    payout = ask(body={"recipient": recipient, "amount_paise": amount_paise})
    while payout["status"] == "paused":      # a person has to decide
        time.sleep(3)
        payout = ask(f"/{payout['id']}")
    return payout["status"] in ("allowed", "approved")

print("pay" if may_pay("Quick Cash Desk", 900000) else "do not pay")`,
});

function Connect({ pass }: { pass: Pass }) {
  const [tab, setTab] = useState<"PowerShell" | "curl" | "Python">("PowerShell");
  if (!pass.key) return <p className="callout mt-6">Only the browser that opened this room has the key for apps. You can answer payments here.</p>;
  const text = snippets(`${location.origin}/api/live/${pass.room}/payouts`, pass.key)[tab];
  return (
    <details className="glass mt-6 px-5 py-3"><summary className="heading flex min-h-11 items-center text-xl">Connect your own app</summary>
      <p className="mt-2 text-quiet">Run this in a terminal and watch the payment appear. Your app gets the answer: allowed, paused, approved or rejected. Its key can ask, and can never say yes.</p>
      <div role="group" aria-label="Language" className="mt-3 flex flex-wrap gap-2">{(["PowerShell", "curl", "Python"] as const).map((t) => <button key={t} type="button" aria-pressed={t === tab} onClick={() => setTab(t)} className={`min-h-11 rounded-full px-4 font-semibold ${t === tab ? "bg-ink text-white" : "bg-white/70 hover:bg-white"}`}>{t}</button>)}</div>
      <pre className="code mt-3 max-h-80 overflow-auto rounded-2xl bg-ink p-4 text-mist" tabIndex={0} aria-label={`${tab} example`}>{text}</pre>
      <div className="mt-3 mb-2"><Copy text={text} label="Copy" /></div>
    </details>
  );
}

function Row({ p, now, onAnswer }: { p: LivePayout; now: number; onAnswer: (yes: boolean) => void }) {
  const yes = p.answers.filter((a) => a.yes).length;
  return (
    <motion.li layout initial={{ x: 36, opacity: 0 }} animate={{ x: 0, opacity: 1 }} transition={{ duration: 0.35 }} className={`glass p-5 ${p.status === "paused" ? "ring-2 ring-gold" : ""}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <p><strong className="heading nums text-xl">{rupees(p.amount_paise)}</strong> to <span className="[overflow-wrap:anywhere]">{p.recipient}</span></p>
        <span className={`rounded-full px-3 py-1 text-[0.95rem] font-semibold ${LOOK[p.status]}`}>{WORD[p.status]}</span>
      </div>
      <p className="mt-1 text-[0.95rem] text-quiet">{p.source}, {ago(p.created_ms, now)}{p.done_ms && p.answers.length > 0 ? `, decided after ${Math.max(1, Math.round((p.done_ms - p.created_ms) / 1000))} s` : ""}</p>
      {p.reasons.length > 0 && <ul className="mt-2 list-disc pl-5">{p.reasons.map((r) => <li key={r.rule}>{r.text}</li>)}</ul>}
      {p.answers.length > 0 && <p className="mt-2 font-semibold">{p.answers.map((a) => `${a.name} said ${a.yes ? "yes" : "no"}`).join(", ")}</p>}
      {p.status === "paused" && (p.yours
        ? <p className="mt-3 callout">{yes} of {p.needs} have said yes. Somebody else has to agree, on another device.</p>
        : <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button onClick={() => onAnswer(true)} aria-label={`Approve ${rupees(p.amount_paise)} to ${p.recipient}`}>Approve</Button>
          <Button look="line" onClick={() => onAnswer(false)} aria-label={`Reject ${rupees(p.amount_paise)} to ${p.recipient}`}>Reject</Button>
          {p.needs > 1 && <span className="text-quiet">{yes} of {p.needs} have said yes</span>}</div>)}
    </motion.li>
  );
}

function Inside({ pass, onLeave }: { pass: Pass; onLeave: () => void }) {
  const { state, line, why, problem, ahead, say } = useRoom(pass);
  const now = useNow() - ahead;
  const waiting = state?.payouts.filter((p) => p.status === "paused" && !p.yours).length ?? 0;
  useEffect(() => { // seen on the tab, even when another one is in front
    const old = document.title.replace(/^\(\d+\) /, "");
    document.title = waiting ? `(${waiting}) ${old}` : old;
    if (waiting && navigator.userActivation?.hasBeenActive) navigator.vibrate?.(120);
    return () => { document.title = old; };
  }, [waiting]);
  if (line === "closed") return <div className="wrap py-12"><Problem message={why || "This room is closed."} /><Button onClick={onLeave}>Open a new room</Button></div>;
  const link = inviteLink(pass);
  return (
    <div className="wrap grid grid-cols-[minmax(0,1fr)] gap-10 py-10 lg:grid-cols-[25rem_minmax(0,1fr)] lg:gap-14">
      <div className="max-lg:order-last">
        <section className="glass p-5 md:p-6">
          <h2 className="heading text-2xl">In this room</h2>
          <ul className="mt-3 flex flex-wrap gap-2">{state?.people.map((p, i) => <li key={i} className="flex items-center gap-2 rounded-full bg-white px-4 py-2 font-semibold"><span aria-hidden="true" className="size-2.5 rounded-full bg-go" />{p.name}{p.you && " (you)"}</li>)}</ul>
          <p className="mt-4">Open this link on your phone, or send it to a colleague. Everybody sees the same, at the same moment.</p>
          <div className="mt-3 flex flex-wrap gap-3"><Copy text={link} label="Copy the link" />
            {"share" in navigator && <Button look="line" onClick={() => void navigator.share({ title: "Jagrith, payments to approve", url: link }).catch(() => undefined)}>Share</Button>}</div>
          <p className="mt-3 text-[0.95rem] text-quiet">Whoever has the link can approve. Give it only to people you trust.</p>
        </section>
        <section className="mt-6">
          <h2 className="heading text-2xl">Send a test</h2>
          <div className="mt-2">{TESTS.map(([name, text, [recipient, amount_paise, times]]) => (
            <button key={name} type="button" disabled={line !== "live"} onClick={() => { for (let i = 0; i < times; i++) say({ do: "test", key: newKey(), recipient, amount_paise }); }}
              className="group flex min-h-14 w-full items-center justify-between gap-4 rounded-2xl px-4 py-3 text-left transition-colors hover:bg-white disabled:opacity-60">
              <span><span className="block font-semibold">{name}</span><span className="text-[0.95rem] text-quiet">{text}</span></span><span aria-hidden="true" className="font-semibold transition-transform group-hover:translate-x-1">Send</span></button>))}</div>
        </section>
        <Connect pass={pass} />
        <button type="button" onClick={onLeave} className="mt-6 min-h-11 px-4 text-quiet underline underline-offset-4">Leave this room</button>
      </div>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="heading text-2xl">Payments</h2>
          <p role="status" className="flex items-center gap-2 font-semibold"><span aria-hidden="true" className={`size-2.5 rounded-full ${line === "live" ? "animate-pulse bg-go" : "bg-gold"}`} />{line === "live" ? "Live" : line === "joining" ? "Joining…" : "Connection lost, trying again…"}</p></div>
        {problem && <Problem message={problem} />}
        {state?.payouts.length === 0 && <p className="callout mt-4">Nothing yet. Send a test, or connect your own app.</p>}
        <ul className="mt-4 grid gap-4"><AnimatePresence initial={false}>{state?.payouts.map((p) => <Row key={p.id} p={p} now={now} onAnswer={(yes) => say({ do: "answer", payout: p.id, yes })} />)}</AnimatePresence></ul>
      </div>
    </div>
  );
}

export function LiveRoom() {
  const [invite, setInvite] = useState(() => invited(location.hash));
  const [pass, setPass] = useState<Pass | null>(() => { const old = savedPass(); return invite && old?.room !== invite.room ? null : old; });
  const [name, setName] = useState(() => savedPass()?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { // take the secret out of the address bar
    const take = () => { const next = invited(location.hash); if (!next) return; history.replaceState(history.state, "", location.pathname); if (savedPass()?.room !== next.room) { setInvite(next); setPass(null); } };
    take(); window.addEventListener("hashchange", take);
    return () => window.removeEventListener("hashchange", take);
  }, []);
  const enter = (e: FormEvent) => {
    e.preventDefault();
    const who = name.trim();
    if (!who || busy) return;
    const go = (p: Pass) => { savePass(p); setPass(p); setInvite(null); };
    if (invite) return go({ ...invite, name: who });
    setBusy(true); setError("");
    openRoom(who).then(go, (x: Error) => setError(x.message)).finally(() => setBusy(false));
  };
  if (pass) return <Inside key={pass.room} pass={pass} onLeave={() => { savePass(null); setPass(null); setInvite(null); }} />;
  return (
    <div className="wrap py-10">
      <form onSubmit={enter} className="stage on-ink mx-auto max-w-[44rem] p-7 md:p-12">
        <h2 className="display text-4xl">{invite ? "Somebody asks for your help" : "Open a live room"}</h2>
        <p className="mt-4 text-lg text-mist">{invite ? "You were invited to approve payments together. Say who you are, so that the others know." : "An app asks before it pays. The question appears on every device in the room at the same moment, and any of them can answer. Your phone, too."}</p>
        <label htmlFor="who" className="mt-6 block font-semibold">Your name in the room</label>
        <input id="who" value={name} onChange={(e) => setName(e.target.value)} maxLength={40} required autoComplete="off" className="mt-1 min-h-12 w-full rounded-xl border border-white/40 bg-white px-4 text-ink" />
        {error && <Problem message={error} onInk />}
        <Button type="submit" look="gold" className="mt-5" disabled={busy || !name.trim()}>{busy ? "Opening…" : invite ? "Join" : "Open the room"}</Button>
        <p className="mt-6 text-[0.95rem] text-mist">The room only gives answers. It is not connected to a bank, and moves no money. It is kept at Cloudflare and deleted when nobody uses it for three days, so use made-up names and no real account numbers.</p>
      </form>
    </div>
  );
}
