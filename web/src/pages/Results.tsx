import { useState } from "react";
import { Load, PageHead, Reveal } from "../components/ui";
import { useApi } from "../lib/api";
import { percent } from "../lib/format";
import type { Measure, Part, Results as Data } from "../lib/types";

const ROWS: [string, (m: Measure) => string][] = [
  ["Unsafe changes caught", (m) => `${m.caught} of ${m.unsafe_cases}`],
  ["Unsafe changes missed", (m) => `${m.missed} of ${m.unsafe_cases}`],
  ["Safe changes wrongly blocked", (m) => `${m.wrongly_blocked} of ${m.safe_cases}`],
  ["Answered UNKNOWN", (m) => String(m.unknown)],
  ["Precision", (m) => percent(m.precision)],
  ["Recall", (m) => percent(m.recall)],
  ["Typical run time", (m) => `${m.median_ms} ms`],
  ["Slowest run", (m) => `${m.slowest_ms} ms`],
];

function Table({ part }: { part: Part }) {
  return (
    <div className="glass overflow-x-auto px-5 py-2 md:px-7"><table className="nums w-full border-collapse text-left">
      <thead><tr className="align-bottom"><th className="py-3 font-normal text-quiet">Measure</th><th className="heading py-3 pr-4 sm:text-lg">MoneyPath</th><th className="py-3 font-semibold">Simple checker</th></tr></thead>
      <tbody>{ROWS.map(([name, show]) => (
        <tr key={name} className="border-t border-line"><th scope="row" className="py-3 pr-3 font-normal">{name}</th>
          <td className="heading py-3 pr-3 text-lg">{show(part.engine)}</td><td className="py-3">{show(part.baseline)}</td></tr>))}
      </tbody>
    </table></div>
  );
}

function Body({ data }: { data: Data }) {
  const sets = [
    ...(data.round2_first_run ? [{ id: "round2first", name: "Round 2, first run", part: data.round2_first_run as Part,
      note: "The number to trust for this version. New Kubernetes cases, labelled first, then run once with the engine frozen." }] : []),
    ...(data.heldout_first_run ? [{ id: "first", name: "Version 1, first run", part: data.heldout_first_run as Part,
      note: "The number to trust for version 1. The engine was frozen and had never been run on these cases." }] : []),
    { id: "development", name: "Development", part: data.splits.development, note: "The engine was improved with these cases, so this result flatters it." },
    { id: "heldout", name: "Version 1 cases, today", part: data.splits.heldout,
      note: "Version 2 was built to close gaps that these cases revealed. This is no longer a clean test." },
    { id: "round2", name: "Round 2, today", part: data.splits.round2,
      note: "The first run revealed a bug with copied secrets, which was fixed. This is no longer a clean test." },
  ];
  const [open, setOpen] = useState(sets[0]!.id);
  const [filter, setFilter] = useState("wrong");
  const chosen = sets.find((s) => s.id === open)!;
  const wrong = chosen.part.cases.filter((c) => !c.engine_correct);
  const rows = filter === "wrong" ? wrong : chosen.part.cases.filter((c) => filter === "all" || c.label === filter);
  return (
    <div className="wrap py-12 lg:py-16">
      <p className="max-w-[70ch] callout text-lg">{data.warning}</p>
      <div role="group" aria-label="Choose a set of cases" className="mt-10 flex flex-wrap gap-2">
        {sets.map((s) => (
          <button key={s.id} type="button" aria-pressed={s.id === open} onClick={() => setOpen(s.id)}
            className={`min-h-11 rounded-full border border-ink/60 px-5 font-semibold transition-colors ${s.id === open ? "bg-ink text-white" : "hover:bg-sheet"}`}>{s.name}</button>
        ))}
      </div>
      <section aria-live="polite" className="mt-6 grid gap-10 lg:grid-cols-[1fr_1.5fr] lg:gap-16">
        <div>
          <h2 className="display text-4xl">{chosen.part.engine.cases} cases</h2>
          <p className="mt-4 max-w-[44ch]">{chosen.note}</p>
          <p className="mt-4 max-w-[44ch] text-quiet">UNKNOWN stops a change, so it counts as a block in precision and recall. The simple checker looks at each setting by itself and never joins them.</p>
        </div>
        <Table part={chosen.part} />
      </section>
      <section className="mt-16">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 className="heading text-3xl">{filter === "wrong" ? `What MoneyPath got wrong (${wrong.length})` : `Cases (${rows.length})`}</h2>
          <label className="flex items-center gap-3">Show
            <select value={filter} onChange={(e) => setFilter(e.target.value)} className="min-h-11 border border-quiet bg-white px-3">
              <option value="wrong">Mistakes only</option><option value="unsafe">Unsafe changes</option><option value="safe">Safe changes</option><option value="all">Everything</option>
            </select>
          </label>
        </div>
        {rows.length === 0 && <p className="mt-6 border-t border-line pt-4">No cases match this choice.</p>}
        <ul className="mt-6">
          {rows.map((c) => (
            <li key={c.id} className="grid gap-x-6 gap-y-1 border-t border-line py-4 md:grid-cols-[4rem_1fr_17rem]">
              <span className="code text-quiet">{c.id}</span>
              <span>{c.reason}</span>
              <span className="nums text-[0.95rem]">
                <span className="block">Label: {c.label}. MoneyPath: {c.engine}.</span>
                <strong className={c.engine_correct ? "text-go" : "text-stop"}>{c.engine_correct ? "Correct" : c.label === "unsafe" ? "Missed" : "Wrongly blocked"}</strong>
              </span>
            </li>
          ))}
        </ul>
      </section>
      <Reveal className="mt-20">
        <h2 className="heading text-3xl">What these numbers cannot tell you</h2>
        <ul className="mt-6 max-w-[72ch]">
          {["How MoneyPath would do on a real company's code. Every case here is a small, made-up project. The Outside code page tells how it did on projects written by others.",
            "Whether an approval matches a payout when the values pass through a database or a complex expression. MoneyPath then says the link is not proven.",
            "Anything about money that leaves through code the policy file does not name.",
            "Anything about secrets, permissions or networks that are set up outside the project files."].map((t) => <li key={t} className="border-t border-line py-4">{t}</li>)}
        </ul>
        <p className="code mt-6 text-quiet">Engine {data.engine_version}, fingerprint {data.engine_fingerprint}, Python {data.python}. Make these numbers again with: python benchmark/run.py</p>
      </Reveal>
    </div>
  );
}

export function Results() {
  const { loaded, reload } = useApi<Data>("/results");
  return (
    <>
      <PageHead title="The results, including the misses."><p>124 labelled changes, half safe and half unsafe. Labels were written before the engine was run on them, and 54 were kept away from development.</p></PageHead>
      {loaded.state === "ready" ? <Body data={loaded.data} /> : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the results">{() => null}</Load></div>}
    </>
  );
}
