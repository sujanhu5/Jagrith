import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { CodeView } from "../components/CodeView";
import { PullRequest } from "../components/PullRequest";
import { Workbench } from "../components/Workbench";
import { RouteGraph } from "../components/RouteGraph";
import { Button, buttonLook, PageHead, Patch, Problem, Verdict } from "../components/ui";
import { call, sendFile } from "../lib/api";
import { HOSTED } from "../hosted/server";
import { pairs } from "../lib/graph";
import { RISK } from "../lib/risks";
import type { Candidate, CodeCheck, Door, Guard, Loc, Report } from "../lib/types";

const CHECKS: [Guard, string, string][] = [
  ["authentication", "Login", "Uses the project's own login if Jagrith can prove it works. Services that only your other services call are taken off the public internet instead."],
  ["amount_limit", "Amount limit", "Refuses amounts above the limit you set."],
  ["approval", "Signed approval", "Every payment needs a signed yes. With the approval desk, ordinary ones get it at once and unusual ones wait for a person."],
];
const SHORT: Record<Guard, string> = { authentication: "login", amount_limit: "limit", approval: "approval" };
const field = "min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4";

function Start({ busy, onFolder, onZip, onGithub }: { busy: string; onFolder: (p: string) => void; onZip: (f: File) => void; onGithub: (l: string) => void }) {
  const [path, setPath] = useState("");
  const [link, setLink] = useState("");
  const [over, setOver] = useState(false);
  const submit = (run: () => void) => (e: FormEvent) => { e.preventDefault(); run(); };
  return (
    <div className={`grid gap-x-12 gap-y-10 ${HOSTED ? "lg:grid-cols-2" : "lg:grid-cols-3"}`}>
      {!HOSTED && <form onSubmit={submit(() => onFolder(path))} className="glass p-5 md:p-7">
        <h2 className="heading text-2xl">A folder on this computer</h2>
        <p className="mt-2 mb-4 text-quiet">The fixes can be written into it, and undone.</p>
        <label className="mb-1 block font-semibold" htmlFor="path">Whole path</label>
        <input id="path" className={field} value={path} onChange={(e) => setPath(e.target.value)} placeholder="D:\work\payments" spellCheck={false} />
        <Button type="submit" className="mt-3 w-full" disabled={!!busy || !path.trim()}>Check this folder</Button>
      </form>}
      <div className="glass p-5 md:p-7">
        <h2 className="heading text-2xl">A ZIP file</h2>
        <p className="mt-2 mb-4 text-quiet">You download the fixed files at the end.</p>
        <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f && !busy) onZip(f); }}
          className={`grid min-h-32 cursor-pointer place-items-center rounded-2xl border-2 border-dashed p-4 text-center font-semibold transition-colors has-focus-visible:outline-3 has-focus-visible:outline-ink ${over ? "border-ink bg-gold" : "border-quiet bg-sheet hover:border-ink"}`}>
          <span>Choose a ZIP, or drop it here</span>
          <input type="file" accept=".zip,application/zip" disabled={!!busy} className="sr-only"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onZip(f); }} />
        </label>
      </div>
      <form onSubmit={submit(() => onGithub(link))} className="glass p-5 md:p-7">
        <h2 className="heading text-2xl">A public GitHub project</h2>
        <p className="mt-2 mb-4 text-quiet">{HOSTED ? "Loads a copy into your browser and checks it there." : "Downloads a copy to this computer and checks it here."}</p>
        <label className="mb-1 block font-semibold" htmlFor="link">Link</label>
        <input id="link" className={field} value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://github.com/owner/project" spellCheck={false} />
        <Button type="submit" className="mt-3 w-full" disabled={!!busy || !link.trim()}>Download and check</Button>
      </form>
    </div>
  );
}

/** The report cut down to one address, so the map stays readable in a large project. */
function only(report: Report, door: Door): Report {
  const all = [...(report.routes ?? []), ...report.protected_routes];
  const mine = door.routes.map((i) => all[i]!);
  const lines = new Set(mine.flatMap(pairs));
  return { ...report, routes: mine.filter((r) => r.status !== "SAFE"), protected_routes: mine.filter((r) => r.status === "SAFE"),
    graph: { nodes: report.graph.nodes, edges: report.graph.edges.filter((e) => lines.has(`${e.from}>${e.to}`)) } };
}

/** A tool has no web address. */
const called = (address: string) => address.replace(/^TOOL /, "AI tool ");

function Mark({ door, guard }: { door: Pick<Door, "missing" | "unconfirmed">; guard: Guard }) {
  const [text, look] = door.missing.includes(guard) ? [`no ${SHORT[guard]}`, "text-stop"]
    : door.unconfirmed.includes(guard) ? [`${SHORT[guard]} not proven`, "text-ink underline decoration-gold decoration-4"] : [`${SHORT[guard]} ok`, "text-go"];
  return <span className={`font-semibold whitespace-nowrap ${look}`}>{text}</span>;
}

function Doors({ check, report }: { check: CodeCheck; report: Report }) {
  const [open, setOpen] = useState(check.doors[0]?.id ?? "");
  const [at, setAt] = useState<Loc | null>(null);
  const [all, setAll] = useState(false);
  const door = check.doors.find((d) => d.id === open) ?? check.doors[0];
  const seen = useMemo(() => door && only(report, door), [report, door]);
  if (!door || !seen) return <p className="mt-8 border-t border-line pt-4">No public address or AI tool was found that leads to the functions chosen below.</p>;
  const route = (seen.routes ?? [])[0] ?? seen.protected_routes[0]!;
  const show = all ? check.doors : check.doors.slice(0, 12);
  return (
    <section className="mt-12 grid grid-cols-[minmax(0,1fr)] gap-10 lg:grid-cols-[25rem_minmax(0,1fr)] lg:gap-12">
      <div>
        <h2 className="heading text-3xl">{check.doors.some((d) => d.address.startsWith("TOOL ")) ? "Addresses and AI tools that reach money" : "Addresses that reach money"} ({check.doors.length})</h2>
        <ul className="mt-5">
          {show.map((d) => (
            <li key={d.id}>
              <button type="button" aria-pressed={d.id === door.id} onClick={() => { setOpen(d.id); setAt(null); }}
                className={`w-full rounded-2xl border-l-4 py-3 pr-2 pl-4 text-left transition-colors ${d.id === door.id ? "border-l-violet bg-white shadow-glass" : "border-l-transparent hover:bg-sheet"}`}>
                <span className="code block font-semibold">{called(d.address)}</span>
                <span className="flex flex-wrap gap-x-4 text-[0.95rem]">{CHECKS.filter(([g]) => g !== "authentication" || !d.address.startsWith("TOOL ") || d.missing.includes(g)).map(([g]) => <Mark key={g} door={d} guard={g} />)}</span>
              </button>
            </li>
          ))}
        </ul>
        {check.doors.length > show.length && <Button look="line" className="mt-4" onClick={() => setAll(true)}>Show all {check.doors.length}</Button>}
      </div>
      <div className="min-w-0">
        <h3 className="code mb-3 text-lg font-semibold">{called(door.address)}</h3>
        {door.address.startsWith("TOOL ") && <p className="mb-3 max-w-[70ch]">An AI agent can call this. The AI already has access, so a login would not stop a trick. A limit and an approval of the exact payment do. <Link className="underline" to="/ai-agents">See it happen</Link></p>}
        <RouteGraph key={door.id} report={seen} />
        <div className="mt-6"><CodeView check={check.id} at={at ?? { file: door.file, line: door.line }} /></div>
        <ol className="mt-6">
          {route.steps.map((s, i) => (
            <li key={s.node + i} className="grid grid-cols-[2rem_1fr] border-t border-line py-3 md:grid-cols-[2rem_1fr_auto] md:gap-4">
              <span className="nums font-semibold">{i + 1}</span><span>{s.text}</span>
              {s.source && <button type="button" onClick={() => setAt(s.source)} className="code col-start-2 min-h-6 text-left underline hover:bg-violet-soft md:col-start-auto">{s.source.file}:{s.source.line}</button>}
            </li>
          ))}
        </ol>
        <p className="border-t border-line pt-3 text-quiet">{route.summary}</p>
      </div>
    </section>
  );
}

function Deeper({ check }: { check: CodeCheck }) {
  const [at, setAt] = useState(0);
  const risk = check.risks[at];
  if (!check.doors.length) return null;
  return (
    <section className="mt-16 glass p-5 md:p-7">
      <h2 className="heading text-3xl">Whose money, and spent only once?</h2>
      <p className="mt-3 max-w-[70ch]">A login, a limit and an approval do not answer these two. Can a logged-in person spend from somebody else's account? Can two requests at the same moment spend the same money?</p>
      {!risk && <p className="mt-4 max-w-[70ch] callout">Nothing was found. That is not proof: this check still misses many real cases. <Link className="underline" to="/outside-code">See how it did on other people's code</Link></p>}
      {risk && <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-[25rem_minmax(0,1fr)] lg:gap-12">
        <ul>{check.risks.map((r, i) => (
          <li key={r.kind + r.door + r.file + r.line}><button type="button" aria-pressed={i === at} onClick={() => setAt(i)}
            className={`w-full rounded-2xl border-l-4 py-3 pr-2 pl-4 text-left transition-colors ${i === at ? "border-l-violet bg-white shadow-glass" : "border-l-transparent hover:bg-sheet"}`}>
            <span className="block font-semibold">{RISK[r.kind]}</span><span className="code block [overflow-wrap:anywhere]">{r.door}</span></button></li>))}</ul>
        <div className="min-w-0">
          <p className="max-w-[70ch]">{risk.text}</p><p className="mt-2 max-w-[70ch]"><strong>What to do:</strong> {risk.advice}</p>
          <div className="mt-4"><CodeView check={check.id} at={risk} /></div>
          <p className="mt-3 text-quiet">Jagrith does not fix these by itself, because only you know who may use which account.</p>
        </div></div>}
    </section>
  );
}

function Pick({ item, on, flip }: { item: Candidate; on: boolean; flip: () => void }) {
  return (
    <label className="grid cursor-pointer grid-cols-[1.75rem_1fr] border-t border-line py-3 has-focus-visible:outline-3 has-focus-visible:outline-ink">
      <input type="checkbox" checked={on} onChange={flip} className="mt-1 size-5 accent-ink" />
      <span><span className="code font-semibold">{item.function}</span> <span className="code text-quiet">{item.file ? `${item.file}:${item.line}` : ""}</span>
        <span className="block text-[0.95rem]">{item.reasons.join(" ")}</span></span>
    </label>
  );
}

function Choices({ check, busy, onScan }: { check: CodeCheck; busy: string; onScan: (c: CodeCheck["choice"]) => void }) {
  const [payouts, setPayouts] = useState(check.choice.payouts);
  const [guards, setGuards] = useState(check.choice.guards);
  const [limit, setLimit] = useState(String(check.choice.limit));
  const [name, setName] = useState("");
  const known = new Set(check.found.payouts.map((c) => c.function));
  const list = [...check.found.payouts.filter((c, i, a) => a.findIndex((x) => x.function === c.function) === i),
    ...payouts.filter((p) => !known.has(p)).map((p): Candidate => ({ function: p, file: "", line: 0, reasons: ["Added by you."], chosen: true, kind: "payout" }))];
  const whole = /^[1-9]\d{0,14}$/.test(limit);
  const add = (e: FormEvent) => { e.preventDefault(); const n = name.trim().replace(/\(\)$/, ""); if (/^[^\W\d]\w*(\.[^\W\d]\w*)?$/u.test(n) && !payouts.includes(n)) setPayouts([...payouts, n]); setName(""); };
  return (
    <details className="mt-14 border-y border-ink" open={check.found.problem === "no_payout"}>
      <summary className="heading flex min-h-14 items-center text-xl">What Jagrith looked for: {payouts.length} money {payouts.length === 1 ? "function" : "functions"}, {Object.keys(guards).length} {Object.keys(guards).length === 1 ? "check" : "checks"}. Change this</summary>
      <div className="grid gap-10 pt-4 pb-8 lg:grid-cols-2">
        <fieldset><legend className="heading text-xl">Functions that move money</legend>
          <p className="mb-3 text-quiet">These are guesses from names and code. You know this project better.</p>
          {list.map((c) => <Pick key={c.function} item={c} on={payouts.includes(c.function)} flip={() => setPayouts(payouts.includes(c.function) ? payouts.filter((p) => p !== c.function) : [...payouts, c.function])} />)}
          <div className="flex gap-2 border-t border-line pt-4">
            <label className="sr-only" htmlFor="more">Name of another function that moves money</label>
            <input id="more" className={field} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add(e)} placeholder="Another function name" spellCheck={false} />
            <Button look="line" onClick={add} disabled={!name.trim()}>Add</Button>
          </div>
        </fieldset>
        <div>
          <fieldset><legend className="heading text-xl">Functions that check the caller</legend>
            <p className="mb-3 text-quiet">A name is not enough. The code must be able to refuse.</p>
            {check.found.guards.length === 0 && <p className="border-t border-line pt-3">None found.</p>}
            {check.found.guards.map((c) => <Pick key={c.function} item={c} on={c.function in guards} flip={() => {
              const next = { ...guards }; if (c.function in next) delete next[c.function]; else next[c.function] = c.kind as Guard; setGuards(next); }} />)}
          </fieldset>
          <label className="mt-8 block font-semibold" htmlFor="limit">Largest amount allowed</label>
          <p className="mb-2 text-quiet">A whole number, in the same units this code uses, such as paise or rupees.</p>
          <input id="limit" inputMode="numeric" className={`${field} nums max-w-60`} value={limit} onChange={(e) => setLimit(e.target.value)} aria-invalid={!whole} />
          {!whole && <p role="alert" className="mt-1 text-stop">Use a whole number above zero.</p>}
          <div className="mt-6"><Button disabled={!!busy || !payouts.length || !whole || check.applied} onClick={() => onScan({ payouts, guards, limit: Number(limit) })}>{busy || "Scan with these choices"}</Button></div>
        </div>
      </div>
    </details>
  );
}

function Fixes({ check, busy, onFix, onAct }: { check: CodeCheck; busy: string; onFix: (doors: string[], checks: Guard[]) => void; onAct: (a: "apply" | "undo") => void }) {
  const bad = check.doors.filter((d) => d.status !== "SAFE");
  const [checks, setChecks] = useState<Guard[]>(check.fix?.checks ?? ["authentication", "amount_limit", "approval"]);
  const [doors, setDoors] = useState<string[]>(check.fix?.chosen ?? bad.filter((d) => d.suggest).map((d) => d.id));
  const [sure, setSure] = useState(false);
  const fix = check.fix;
  const flip = <T,>(list: T[], item: T) => list.includes(item) ? list.filter((x) => x !== item) : [...list, item];
  const still = fix?.doors.filter((d) => d.after !== "SAFE") ?? [];
  const count = (when: "before" | "after", status: string) => fix?.doors.filter((d) => d[when] === status).length ?? 0;
  if (!bad.length) return null;
  return (
    <section className="mt-16 glass p-5 md:p-8">
      <h2 className="display text-4xl">Fix the code</h2>
      <p className="mt-3 max-w-[65ch]">Jagrith adds checks in front of these addresses, in its own copy, and scans again. The functions themselves are not edited. Your files stay as they are until you say so.</p>
      <div className="mt-8 grid gap-10 lg:grid-cols-2">
        <fieldset disabled={check.applied}><legend className="heading text-xl">What to add</legend>
          {CHECKS.map(([id, title, text]) => (
            <label key={id} className="grid cursor-pointer grid-cols-[1.75rem_1fr] border-t border-line py-3">
              <input type="checkbox" className="mt-1 size-5 accent-ink" checked={checks.includes(id)} onChange={() => setChecks(flip(checks, id))} />
              <span><strong>{title}</strong><span className="block text-[0.95rem] text-quiet">{text}</span></span>
            </label>))}
        </fieldset>
        <fieldset disabled={check.applied}><legend className="heading text-xl">Where ({doors.length} of {bad.length})</legend>
          <div className="max-h-80 overflow-y-auto border-t border-line pr-2">
            {bad.map((d) => (
              <label key={d.id} className="grid cursor-pointer grid-cols-[1.75rem_1fr] border-b border-line py-2.5">
                <input type="checkbox" className="mt-0.5 size-5 accent-ink" checked={doors.includes(d.id)} onChange={() => setDoors(flip(doors, d.id))} />
                <span><span className="code font-semibold">{called(d.address)}</span>{!d.suggest && <span className="block text-[0.95rem] text-quiet">Left out: this looks like a status page, and may not reach money.</span>}</span>
              </label>))}
          </div>
        </fieldset>
      </div>
      {!check.applied && <Button className="mt-6" disabled={!!busy || !checks.length || !doors.length} onClick={() => { setSure(false); onFix(doors, checks); }}>{busy || (fix ? "Write the fixes again" : "Write the fixes")}</Button>}
      {fix && fix.files.length === 0 && <p className="mt-6">Nothing could be added safely with these choices.</p>}
      {fix && (
        <div aria-live="polite" className="mt-10">
          {fix.files.length > 0 && <>
            <p className="display nums text-5xl"><span className="text-stop">{count("before", "UNSAFE")}</span> <span className="text-quiet">to</span> <span className={count("after", "UNSAFE") ? "text-stop" : "text-go"}>{count("after", "UNSAFE")}</span></p>
            <p className="heading mt-2 text-xl">unsafe addresses, before and after the fix, by a new scan</p>
            {count("before", "UNKNOWN") + count("after", "UNKNOWN") > 0 && <p className="mt-1">Not certain: {count("before", "UNKNOWN")} before, {count("after", "UNKNOWN")} after.</p>}
          </>}
          {(fix.left.length > 0 || still.length > 0) && (
            <div className="mt-8"><h3 className="heading text-xl">Still needs you</h3>
              <ul className="mt-3">
                {fix.left.map((l) => <li key={l.door + l.check} className="border-t border-line py-3"><span className="code font-semibold">{called(l.door)}</span> <strong>{l.check}.</strong> {l.why}</li>)}
                {still.filter((d) => !fix.left.some((l) => l.door === d.address)).map((d) => (
                  <li key={d.id} className="border-t border-line py-3"><span className="code font-semibold">{called(d.address)}</span> {!fix.chosen.includes(d.id) ? "Not chosen for a fix." : d.why || `Still without ${d.missing.map((g) => SHORT[g]).join(", ")}.`}</li>))}
              </ul></div>)}
          {fix.notes.length > 0 && <div className="mt-8 callout"><h3 className="heading text-xl">Before you use it</h3><ul className="mt-2 list-disc pl-5">{fix.notes.map((n) => <li key={n} className="mt-1">{n}</li>)}</ul></div>}
          {fix.files.length > 0 && <>
            <h3 className="heading mt-8 text-xl">The exact changes ({fix.files.length} files)</h3>
            {fix.files.map((f) => (
              <details key={f.name} open={!f.new && fix.files.length < 6} className="mt-3 overflow-hidden rounded-2xl border border-line bg-white/60">
                <summary className="code flex min-h-11 items-center px-4 font-semibold">{f.name}{f.new ? " (new file)" : ""}</summary><Patch text={f.patch} />
              </details>))}
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <a className={buttonLook("line")} href={`/api/check/${check.id}/fixed.zip`} download>Download the changed files</a>
              <a className={buttonLook("line")} href={`/api/check/${check.id}/fixed.patch`} download>Download as a patch</a>
              {check.can_apply && !check.applied && !sure && <Button look="gold" className="hover:bg-ink hover:text-white" disabled={!!busy} onClick={() => setSure(true)}>Write into my folder…</Button>}
            </div>
            {check.can_apply && !check.applied && sure && (
              <div role="group" aria-label="Confirm" className="mt-5 border-4 border-ink bg-white p-5">
                <p className="heading text-xl">Change {fix.files.length} files in {check.name}?</p>
                <p className="mt-2 max-w-[60ch]">The old versions are kept, and you can undo this here until Jagrith is closed. Run your own tests afterwards, because Jagrith never runs your code.</p>
                <div className="mt-4 flex flex-wrap gap-3"><Button look="gold" className="hover:bg-ink hover:text-white" disabled={!!busy} onClick={() => { setSure(false); onAct("apply"); }}>Yes, change my files</Button><Button look="line" onClick={() => setSure(false)}>No</Button></div>
              </div>)}
            {check.applied && <div className="mt-5 flex flex-wrap items-center gap-4 border-4 border-go bg-white p-5"><p className="mr-auto"><span className="heading block text-xl">Written into your folder</span>Next: <Link to="/approvals" className="underline">connect this app to the approval desk</Link>, so that payments can go through.</p><Button look="line" disabled={!!busy} onClick={() => onAct("undo")}>{busy || "Undo"}</Button></div>}
          </>}
        </div>)}
    </section>
  );
}

function Proof({ check }: { check: CodeCheck }) {
  const tests = check.proof.reduce((sum, p) => sum + p.tests, 0);
  if (!tests) return null;
  return (
    <section className="mt-16 grid grid-cols-[minmax(0,1fr)] gap-x-12 gap-y-6 glass p-5 md:p-7 lg:grid-cols-[1fr_1.2fr]">
      <div>
        <h2 className="display text-4xl">Do not take our word for it</h2>
        <p className="mt-4 max-w-[55ch]">Jagrith wrote <strong className="nums">{tests} {tests === 1 ? "test" : "tests"}</strong> that attack these addresses. Jagrith never runs your code, so you run them. They fail now, and pass once the holes are closed.</p>
        <p className="mt-3 max-w-[55ch]">No money can move: the functions that pay are replaced first, and connections to other computers are refused. Still, use a copy or a development computer.</p>
        <div className="mt-5"><a className={buttonLook("ink")} href={`/api/check/${check.id}/proof.zip`} download>Download the tests</a></div>
      </div>
      <div>
        <h3 className="font-semibold">Unpack it into the project, and run in {check.proof.length === 1 ? "that folder" : "each of these folders"}</h3>
        <pre className="code mt-2 overflow-x-auto rounded-2xl bg-ink p-4 text-mist" tabIndex={0} aria-label="Commands">{check.proof.map((p) => { const cut = p.name.lastIndexOf("tests/"), at = p.name.slice(0, cut).replace(/\/$/, ""); return `${at ? `cd ${at}\n` : ""}python -m pytest ${p.name.slice(cut)}`; }).join("\n\n")}</pre>
        <dl className="mt-4">{[["Failed", "text-stop", "The attack reached the money. The hole is real."], ["Passed", "text-go", "The attack was stopped, and the same request done properly got through."], ["Skipped", "text-ink", "Neither got through, so the test cannot tell. It says why."]].map(([word, look, text]) => (
          <div key={word} className="grid grid-cols-[5.5rem_1fr] border-t border-line py-2"><dt className={`font-semibold ${look}`}>{word}</dt><dd>{text}</dd></div>))}</dl>
        {check.proof.map((p) => <details key={p.name} className="border-t border-line"><summary className="code flex min-h-11 items-center font-semibold">Read {p.name}</summary><pre className="code max-h-96 overflow-auto rounded-2xl bg-ink p-4 text-mist" tabIndex={0} aria-label={p.name}>{p.text}</pre></details>)}
      </div>
    </section>
  );
}

function NoAnswer({ check, children }: { check: CodeCheck; children?: ReactNode }) {
  const { languages, frameworks, problem } = check.found;
  const seen = [...frameworks, ...Object.entries(languages).map(([k, n]) => `${k} (${n} files)`)].join(", ");
  return (
    <div className="mt-8 callout">
      <h2 className="heading text-2xl">{problem === "no_payout" ? "No function that moves money was found" : "Jagrith cannot judge this project yet"}</h2>
      <p className="mt-2 max-w-[65ch]">{problem === "no_payout" ? "That does not mean it is safe. If you know which function pays, add its name below and scan."
        : "It reads Python projects built with FastAPI or Flask, and Python tools for AI agents. This is not a SAFE result: nothing was checked."}</p>
      {seen && <p className="mt-2 text-quiet">Found: {seen}.</p>}
      {children}
    </div>
  );
}

export function CheckCode() {
  const [params, setParams] = useSearchParams();
  const change = params.get("what") === "change";
  const [check, setCheck] = useState<CodeCheck | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [round, setRound] = useState(0);
  const top = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const work = async (label: string, run: () => Promise<CodeCheck>, fresh = false) => {
    setBusy(label); setError("");
    try {
      const next = await run();
      if (!alive.current) return;
      setCheck(next);
      if (fresh) { setRound((n) => n + 1); setTimeout(() => top.current?.scrollIntoView?.({ block: "start" }), 0); }
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    } finally {
      if (alive.current) setBusy("");
    }
  };
  // The home page hands over a link that somebody typed there. A web address alone can never start a download.
  const place = useLocation(), go = useNavigate();
  const given = (place.state as { link?: string } | null)?.link;
  useEffect(() => {
    if (!given) return;
    void go(place.pathname, { replace: true, state: null });
    void work("Downloading and reading…", () => call("/check/github", { link: given }), true);
  }, [given]);
  const at = (action: string) => `/check/${check!.id}/${action}`;
  const { report } = check ?? {};
  return (
    <>
      <PageHead title="Check your own code." about={change ? "pull-requests" : "find-open-routes"}><p>Give Jagrith a real project. It finds the functions that move money, shows every public address that reaches them, and writes the missing checks. Your code is only read, never run, and it stays {HOSTED ? "in your browser" : "on this computer"}.</p>
        <div role="group" aria-label="What to check" className="mt-7 flex flex-wrap justify-center gap-2">
          {([[false, "A whole project"], [true, "A pull request"]] as const).map(([id, name]) => (
            <button key={name} type="button" aria-pressed={id === change} onClick={() => setParams(id ? { what: "change" } : {}, { replace: true })}
              className={`min-h-11 rounded-full px-5 font-semibold transition-colors ${id === change ? "bg-ink text-white" : "bg-white/70 hover:bg-white"}`}>{name}</button>))}
        </div>
      </PageHead>
      {change && <div className="wrap py-12 lg:py-16"><PullRequest /></div>}
      <div ref={top} hidden={change} className="wrap scroll-mt-16 py-12 lg:py-16" aria-busy={!!busy}>
        {error && <Problem message={error} />}
        {!check && !change && <Workbench onReport={(next) => { setError(""); setCheck(next); setRound((n) => n + 1); setTimeout(() => top.current?.scrollIntoView?.({ block: "start" }), 0); }} />}
        {!check && <h2 className="display mt-20 mb-8 text-[clamp(1.9rem,4vw,3rem)]">Or give it a whole project</h2>}
        {!check && <Start busy={busy} onFolder={(path) => work("Reading the folder…", () => call("/check/folder", { path }), true)}
          onZip={(file) => work("Reading the ZIP…", () => sendFile(`/check/zip?name=${encodeURIComponent(file.name)}`, file), true)}
          onGithub={(link) => work("Downloading and reading…", () => call("/check/github", { link }), true)} />}
        {!check && <p role="status" className="heading mt-8 min-h-8 text-xl">{busy}</p>}
        {!check && <p className="max-w-[70ch] border-t border-line pt-4 text-quiet">It reads Python projects built with FastAPI or Flask and tools for AI agents, such as MCP servers, with Docker Compose, Kubernetes or simple Terraform files. It never copies .env files. For other languages it says that it cannot judge.</p>}
        {check && (
          <>
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div><h2 className="display text-4xl [overflow-wrap:anywhere]">{check.name}</h2><p className="nums mt-2 text-quiet">{check.files_read} files read{check.found.services.length > 0 && `, services: ${check.found.services.join(", ")}`}</p></div>
              <Button look="line" disabled={!!busy} onClick={() => { setCheck(null); setError(""); }}>Check another project</Button>
            </div>
            {check.found.notes.map((n) => <p key={n} className="mt-3 callout">{n}</p>)}
            {check.found.problem === "no_app" && !report && <NoAnswer check={check} />}
            {check.found.problem === "no_payout" && !report && <NoAnswer check={check} />}
            {report && <div className="mt-8" aria-live="polite"><Verdict status={report.result} note={`Scanned in ${check.scan_ms} ms`} /></div>}
            {report && <Doors key={`d${round}`} check={check} report={report} />}
            {report && <Deeper key={`r${round}`} check={check} />}
            {report && report.issues.length > 0 && (
              <details className="mt-10 border-y border-line"><summary className="flex min-h-12 items-center font-semibold">Parts Jagrith could not read ({report.issues.length})</summary>
                <ul className="pb-4">{report.issues.map((i) => <li key={i.message + i.file + i.line} className="border-t border-line py-2">{i.message} <span className="code text-quiet">{i.file}:{i.line}</span></li>)}</ul></details>)}
            {report && <Proof check={check} />}
            {check.found.problem !== "no_app" && <Choices key={`c${round}`} check={check} busy={busy} onScan={(c) => work("Scanning…", () => call(at("scan"), c), true)} />}
            {report && <Fixes key={`f${round}`} check={check} busy={busy} onFix={(doors, checks) => work("Writing and scanning again…", () => call(at("fix"), { doors, checks }))}
              onAct={(a) => work(a === "apply" ? "Writing…" : "Undoing…", () => call(at(a), {}))} />}
          </>
        )}
      </div>
    </>
  );
}
