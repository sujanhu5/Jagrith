import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { call } from "../lib/api";
import { EMPTY, EXAMPLES, type Example, type Tweak } from "../lib/examples";
import { RISK } from "../lib/risks";
import type { CodeCheck, Guard } from "../lib/types";
import { Button, Problem, Verdict } from "./ui";

const WORD: Record<Guard, string> = { authentication: "login", amount_limit: "amount limit", approval: "approval" };
const WAIT = import.meta.env.MODE === "test" ? 0 : 600;
const DOT = { SAFE: "bg-go", UNSAFE: "bg-stop" };

/** Real small projects in an editor. Every change is checked again by itself. */
export function Workbench({ onReport }: { onReport: (check: CodeCheck) => void }) {
  const [example, setExample] = useState<Example>(EXAMPLES[0]!);
  const [files, setFiles] = useState(example.files);
  const [open, setOpen] = useState(example.look);
  const [on, setOn] = useState<string[]>([]);
  const [check, setCheck] = useState<CodeCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState<string | null>(null);
  const turn = useRef(0), box = useRef<HTMLDivElement>(null);
  const text = files[open] ?? "";

  useEffect(() => {
    const mine = ++turn.current;
    setBusy(true);
    const timer = setTimeout(() => {
      call<CodeCheck>("/check/text", { name: example.title, files }).then(
        (next) => { if (mine === turn.current) { setCheck(next); setError(""); setBusy(false); } },
        (e: Error) => { if (mine === turn.current) { setCheck(null); setError(e.message); setBusy(false); } });
    }, WAIT);
    return () => clearTimeout(timer);
  }, [files, example]);
  useEffect(() => () => { turn.current++; }, []);

  const start = (e: Example) => {
    if (e !== example || files !== e.files) setCheck(null); // else nothing changes, and the answer stays
    setExample(e); setFiles(e.files); setOpen(e.look); setOn([]); setError(""); setName(null);
  };
  const goTo = useCallback((file: string, line: number) => {
    setOpen(file);
    requestAnimationFrame(() => box.current?.scrollTo?.({ top: Math.max(0, (line - 6) * 24), behavior: "smooth" }));
  }, []);
  const turnOn = (t: Tweak) => {
    const now = files[t.file] ?? "", back = on.includes(t.name), [from, to] = back ? [t.replace, t.find] : [t.find, t.replace];
    if (!from || now.split(from).length !== 2) return;
    const next = now.replace(from, () => to);
    setFiles({ ...files, [t.file]: next }); setOn(back ? on.filter((n) => n !== t.name) : [...on, t.name]);
    goTo(t.file, now.slice(0, now.indexOf(from)).split("\n").length);
  };
  const can = (t: Tweak) => { const from = on.includes(t.name) ? t.replace : t.find; return !!from && (files[t.file] ?? "").split(from).length === 2; };
  const addFile = (e: FormEvent) => {
    e.preventDefault();
    const path = (name ?? "").trim();
    if (!/^[\w./-]{1,100}$/.test(path) || path.includes("..") || path.startsWith("/")) return setError("Use a name such as payments/main.py or docker-compose.yml.");
    if (!(path in files)) setFiles({ ...files, [path]: "" });
    setOpen(path); setName(null); setError("");
  };
  const marks = useMemo(() => new Map([...(check?.doors.filter((d) => d.status !== "SAFE" && d.file === open).map((d) => [d.line, "bg-stop text-white"] as const) ?? []),
    ...(check?.risks.filter((r) => r.file === open).map((r) => [r.line, "bg-gold text-ink"] as const) ?? [])]), [check, open]);
  const lines = text.split("\n").length;
  const bad = check?.doors.filter((d) => d.status !== "SAFE") ?? [], good = check?.doors.filter((d) => d.status === "SAFE") ?? [];

  return (
    <section aria-labelledby="bench">
      <h2 id="bench" className="display text-[clamp(1.9rem,4vw,3rem)]">Change the code, watch the money</h2>
      <p className="mt-3 max-w-[64ch] text-lg text-quiet">Pick one of these small projects, or write your own. Every change that you make is checked again within a second or two.</p>
      <div role="group" aria-label="Examples" className="mt-6 flex flex-wrap gap-2">
        {[...EXAMPLES, EMPTY].map((e) => <button key={e.id} type="button" aria-pressed={e.id === example.id} onClick={() => start(e)} className={`min-h-11 rounded-full px-5 font-semibold transition-colors ${e.id === example.id ? "bg-ink text-white" : "bg-white/70 hover:bg-white"}`}>{e.title}</button>)}
      </div>
      <p className="mt-4 text-lg">{example.about}</p>
      {example.tweaks.length > 0 && <div role="group" aria-label="Changes to try" className="mt-4 flex flex-wrap items-center gap-2"><span className="mr-1 font-semibold">Change it:</span>
        {example.tweaks.map((t) => <button key={t.name} type="button" aria-pressed={on.includes(t.name)} disabled={!can(t)} onClick={() => turnOn(t)}
          className={`min-h-11 rounded-2xl border px-4 text-left transition-colors disabled:opacity-60 ${on.includes(t.name) ? "border-ink bg-violet font-semibold" : "border-ink/40 bg-white/60 hover:border-ink"}`}>{t.name}</button>)}
        <button type="button" onClick={() => start(example)} className="min-h-11 px-3 underline underline-offset-4">Start this one again</button></div>}
      <div className="mt-5 grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[1.45fr_1fr]">
        <div className="stage on-ink flex flex-col overflow-hidden p-0!">
          <div role="group" aria-label="Files" className="flex flex-wrap items-center gap-1 border-b border-white/15 p-2">
            {Object.keys(files).map((f) => <button key={f} type="button" aria-pressed={f === open} onClick={() => { setOpen(f); box.current?.scrollTo?.({ top: 0 }); }} className={`code min-h-11 rounded-xl px-4 ${f === open ? "bg-white/15 text-white" : "text-mist hover:text-white"}`}>{f}</button>)}
            {name === null ? <button type="button" onClick={() => setName("")} className="min-h-11 rounded-xl px-4 text-mist hover:text-white">+ File</button>
              : <form onSubmit={addFile} className="flex items-center gap-2"><label className="sr-only" htmlFor="new-file">Name of the new file</label><input id="new-file" value={name} onChange={(e) => setName(e.target.value)} placeholder="payments/main.py" autoFocus spellCheck={false} className="code min-h-11 w-48 rounded-xl border border-white/40 bg-transparent px-3 text-white placeholder:text-mist" /><button type="submit" className="min-h-11 px-2 text-mint">Add</button></form>}
            {Object.keys(files).length > 1 && !(open in example.files) && <button type="button" onClick={() => { const { [open]: _, ...rest } = files; setFiles(rest); setOpen(Object.keys(rest)[0]!); }} className="min-h-11 px-3 text-mist hover:text-white">Remove {open}</button>}
          </div>
          <div ref={box} className="h-[34rem] overflow-auto py-4">
            <div className="grid min-w-max grid-cols-[3.4rem_minmax(0,1fr)]">
              <div aria-hidden="true" className="code text-right leading-6 text-[#8fa79f] select-none">{Array.from({ length: lines }, (_, i) => <span key={i} className={`mr-2 block rounded-md pr-2 ${marks.get(i + 1) ?? ""}`}>{i + 1}</span>)}</div>
              <textarea aria-label={`Code of ${open}`} value={text} onChange={(e) => setFiles({ ...files, [open]: e.target.value })} spellCheck={false} autoCapitalize="off" autoCorrect="off" wrap="off" rows={lines}
                style={{ width: `${Math.max(40, ...text.split("\n").map((l) => l.length)) + 4}ch` }} className="code block min-w-full resize-none overflow-hidden bg-transparent pl-2 leading-6 whitespace-pre text-white outline-none" />
            </div>
          </div>
        </div>
        <div aria-live="polite" aria-busy={busy} className="min-w-0">
          <p className="flex min-h-7 items-center gap-2 font-semibold"><span aria-hidden="true" className={`size-2.5 rounded-full ${busy ? "animate-pulse bg-gold" : "bg-go"}`} />{busy ? "Checking…" : check ? `Checked in ${check.scan_ms} ms` : ""}</p>
          {error && <Problem message={error} />}
          {check?.report && <div className={`mt-3 transition-opacity ${busy ? "opacity-60" : ""}`}>
            <Verdict status={check.report.result} />
            <ul className="mt-4 grid gap-3">
              {bad.map((d) => <li key={d.id}><button type="button" onClick={() => goTo(d.file, d.line)} className="glass w-full p-4 text-left hover:bg-white"><span className="code font-semibold">{d.address.replace("TOOL ", "AI tool ")}</span>
                <span className="mt-2 flex flex-wrap gap-2">{d.missing.map((g) => <span key={g} className="rounded-full bg-stop-soft px-3 py-1 text-[0.95rem] font-semibold text-stop">no {WORD[g]}</span>)}{d.unconfirmed.map((g) => <span key={g} className="rounded-full bg-gold px-3 py-1 text-[0.95rem] font-semibold text-ink">{WORD[g]} not proven</span>)}</span>
                <span className="mt-2 block text-[0.95rem] text-quiet">{d.file}, line {d.line}</span></button></li>)}
              {good.map((d) => <li key={d.id} className="flex flex-wrap items-center gap-3 px-4"><span aria-hidden="true" className={`size-2.5 rounded-full ${DOT.SAFE}`} /><span className="code">{d.address.replace("TOOL ", "AI tool ")}</span><span className="text-quiet">has every check</span></li>)}
              {check.risks.map((r) => <li key={r.kind + r.door}><button type="button" onClick={() => goTo(r.file, r.line)} className="callout block w-full text-left"><strong>Warning: {RISK[r.kind]}</strong><span className="mt-1 block">{r.text}</span><span className="mt-1 block text-quiet">{r.file}, line {r.line}</span></button></li>)}
            </ul>
            <Button className="mt-5 w-full" disabled={busy} onClick={() => onReport(check)}>{bad.length ? "Show the way in, and fix it" : "Show the whole report"}</Button>
          </div>}
          {check && !check.report && <p className="callout mt-3">{check.found.problem === "no_payout" ? "No function that moves money was found. That is not a SAFE result: nothing was checked." : "This is not a project that Jagrith can read yet. It needs a FastAPI or Flask app, or tools for an AI agent. This is not a SAFE result."}</p>}
        </div>
      </div>
    </section>
  );
}
