import { useEffect, useRef, useState } from "react";
import { RouteGraph } from "../components/RouteGraph";
import { RouteSteps } from "../components/RouteSteps";
import { Button, Load, PageHead, Patch, Problem, Verdict } from "../components/ui";
import { call, useApi } from "../lib/api";
import { badRoutes } from "../lib/graph";
import type { DemoStart, FixReply, Report, ScanReply } from "../lib/types";

type Stage = { name: "start" } | { name: "scanned"; scan: ScanReply } | { name: "fixed"; scan: ScanReply; fixed: FixReply };

function Demo({ demo }: { demo: DemoStart }) {
  const [picked, setPicked] = useState<string[]>([demo.changes[0]!.id]);
  const [stage, setStage] = useState<Stage>({ name: "start" });
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const latest = useRef(0);
  const chosen = demo.changes.filter((c) => picked.includes(c.id));
  const body = { system: demo.system, change_ids: chosen.map((c) => c.id) };
  useEffect(() => () => { latest.current++; }, []);

  const work = async (label: string, run: () => Promise<Stage>) => {
    const turn = ++latest.current;
    setBusy(label); setError("");
    try {
      const next = await run();
      if (turn === latest.current) setStage(next);
    } catch (e) {
      if (turn === latest.current) setError((e as Error).message);
    } finally {
      if (turn === latest.current) setBusy("");
    }
  };
  const pick = (id: string) => { latest.current++; setPicked(picked.includes(id) ? picked.filter((p) => p !== id) : [...picked, id]); setStage({ name: "start" }); setBusy(""); setError(""); };
  const scan = () => work("Scanning…", async () => ({ name: "scanned", scan: await call<ScanReply>("/demo/scan", body) }));
  const fix = (s: ScanReply) => work("Applying and scanning again…", async () => ({
    name: "fixed", scan: s, fixed: await call<FixReply>("/demo/fix", body) }));

  const report: Report = stage.name === "fixed" ? stage.fixed.report ?? stage.scan.report
    : stage.name === "scanned" ? stage.scan.report : demo.baseline.report;
  const time = stage.name === "fixed" ? stage.fixed.scan_ms : stage.name === "scanned" ? stage.scan.scan_ms : demo.baseline.scan_ms;
  const says = stage.name === "fixed" ? "After the fix" : stage.name === "scanned" ? "After your change" : "Before any change";
  const bad = badRoutes(report);
  const suggestion = stage.name === "start" ? null : stage.scan.fix;

  return (
    <div className="wrap grid grid-cols-[minmax(0,1fr)] gap-10 py-12 lg:grid-cols-[22rem_minmax(0,1fr)] lg:gap-14 lg:py-16">
      <div>
        <fieldset>
          <legend className="heading mb-4 text-2xl">Pick one or more changes</legend>
          {demo.changes.map((c) => (
            <label key={c.id} className={`relative block cursor-pointer border-t border-line py-3 pr-2 pl-4 transition-colors has-focus-visible:outline-3 has-focus-visible:outline-ink ${picked.includes(c.id) ? "border-l-4 border-l-gold bg-sheet" : "border-l-4 border-l-transparent hover:bg-sheet"}`}>
              <input type="checkbox" value={c.id} checked={picked.includes(c.id)} onChange={() => pick(c.id)} className="absolute top-4 right-2 size-5 accent-ink" />
              <span className="block pr-8 font-semibold">{c.title}</span>
              <span className="block text-[0.95rem] text-quiet">{c.detail}</span>
            </label>
          ))}
        </fieldset>
        <div className="mt-6">
          {chosen.length === 0 && <p>Pick a change to see the lines it edits.</p>}
          {chosen.map((c) => (
            <div key={c.id} className="mb-4">
              <p className="code mb-2 text-quiet">{c.file}, line {c.line}</p>
              <Patch text={[...(c.before ? c.before.split("\n").map((l) => `- ${l}`) : []), ...c.after.split("\n").map((l) => `+ ${l}`)].join("\n")} />
            </div>
          ))}
          <Button look="ink" className="mt-4 w-full" onClick={scan} disabled={!!busy || !chosen.length}>{busy || (stage.name === "start" ? "Make the change and scan" : "Scan again")}</Button>
        </div>
      </div>
      <div className="min-w-0" aria-busy={!!busy}>
        {error && <Problem message={error} onRetry={stage.name === "scanned" ? () => fix(stage.scan) : scan} />}
        <div aria-live="polite">
          <h2 className="mb-2 font-semibold">{says}</h2>
          <Verdict status={report.result} note={time === null ? undefined : `Scanned in ${Math.round(time)} ms`} />
        </div>
        <RouteGraph report={report} />
        <p className="flex flex-wrap gap-x-6 gap-y-1 py-3 text-[0.95rem] text-quiet">
          {[["bg-go", "all three checks"], ["bg-stop", "unsafe route"], ["bg-gold", "not confirmed"], ["bg-line", "open, but leads to no payout"]].map(([look, text]) => (
            <span key={text} className="flex items-center gap-2"><span aria-hidden="true" className={`size-3 ${look}`} />{text}</span>
          ))}
        </p>
        <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-6">
          {stage.name === "scanned" && report.result !== "SAFE" && stage.scan.alone.length > 0 && stage.scan.alone.every((a) => a.result === "SAFE") && (
            <p className="heading border-l-8 border-gold bg-sheet p-5 text-2xl md:p-7">Each of these changes is SAFE alone. Only together do they open the route.</p>
          )}
          {bad.map((r, i) => <RouteSteps key={i} route={r} />)}
          {report.issues.map((i) => <Problem key={i.message + i.line} message={`Could not check: ${i.message} (${i.file}:${i.line})`} />)}
          {bad.length === 0 && stage.name !== "start" && (
            <p className="border-t border-line pt-4">
              {stage.name === "fixed" ? "The fix is in place and a new scan found no unsafe route."
                : `Nothing to fix. The ${report.protected_routes.length} routes that reach live money still have all three checks.`}
            </p>
          )}
          {report.protected_routes.some((r) => Object.keys(r.approval_covers).length > 0) && (
            <section className="border-t border-line pt-5">
              <h3 className="heading text-xl">Is the approval about the payout that is sent?</h3>
              <dl className="mt-3">
                {report.protected_routes.map((r, i) => (
                  <div key={i} className="grid gap-1 border-t border-line py-3 md:grid-cols-2">
                    <dt>{r.steps.find((s) => s.kind === "endpoint")!.node.slice("endpoint:".length)}</dt>
                    <dd className="text-quiet">{Object.entries(r.approval_covers).map(([f, v]) => `${f}: ${v === "tied" ? "proven" : "not proven"}`).join(", ")}</dd>
                  </div>
                ))}
              </dl>
            </section>
          )}
          {suggestion && (
            <section className="border-t-4 border-gold bg-sheet p-5 md:p-7">
              <h3 className="heading text-2xl">{stage.name === "fixed" ? "Fix applied" : "Suggested fix"}</h3>
              <p className="mt-2 mb-4">{suggestion.description}</p>
              <Patch text={suggestion.patch} />
              <p className="mt-4">{suggestion.verified ? "Verified: MoneyPath applied this to a temporary copy, scanned again and got SAFE."
                : "Not verified: a new scan did not come back SAFE with this fix alone."}</p>
              {stage.name === "scanned" && <Button look="gold" className="mt-4 hover:bg-ink hover:text-white" disabled={!!busy} onClick={() => fix(stage.scan)}>{busy || "Apply the fix and scan again"}</Button>}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

export default function LiveDemo() {
  const [system, setSystem] = useState("cloud");
  const { loaded, reload } = useApi<DemoStart>(`/demo?system=${system}`);
  return (
    <>
      <PageHead title="Change one line. See where money can go.">
        <p>PayNest is a fictional payments company. Each choice below edits a temporary copy of its real project files and runs the real engine on it.</p>
        <div role="group" aria-label="Choose how PayNest is set up" className="mt-7 flex flex-wrap gap-2">
          {[{ id: "cloud", title: "Kubernetes" }, { id: "compose", title: "Docker Compose" }].map((s) => (
            <button key={s.id} type="button" aria-pressed={s.id === system} onClick={() => setSystem(s.id)}
              className={`min-h-11 border px-4 font-semibold transition-colors ${s.id === system ? "border-gold bg-gold text-ink" : "border-mist text-white hover:border-gold hover:text-gold"}`}>{s.title}</button>
          ))}
        </div>
      </PageHead>
      {loaded.state === "ready" ? <Demo key={loaded.data.system} demo={loaded.data} />
        : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the PayNest demo">{() => null}</Load></div>}
    </>
  );
}
