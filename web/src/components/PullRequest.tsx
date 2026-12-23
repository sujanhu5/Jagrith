import { useEffect, useRef, useState, type FormEvent } from "react";
import { call } from "../lib/api";
import type { Guard, PullReview } from "../lib/types";
import { RISK } from "../lib/risks";
import { LivePulls } from "./LivePulls";
import { Button, Patch, Problem } from "./ui";

const WORKFLOW = `name: Jagrith
on: pull_request
permissions:
  contents: read
jobs:
  money:
    runs-on: ubuntu-latest
    steps:
      - uses: sujanhu5/Jagrith@main
`;
const WORD: Record<Guard, string> = { authentication: "login", amount_limit: "amount limit", approval: "approval" };
const LOOK = {
  blocked: ["Blocked", "bg-stop text-white"], passed: ["Passed", "bg-go text-white"], not_checked: ["Not checked", "bg-gold text-ink"],
} as const;
const CHANGES = [["risky", "Add quick refunds"], ["lost-login", "Let partners start payouts"], ["raised-limit", "Raise the payout limit"], ["late-check", "Make payouts faster"], ["someone-else", "Transfer between accounts"], ["harmless", "Show the account name"]] as const;
/** Everything but the long new file, which is the same in every fix. */
const edits = (patch: string) => patch.split(/^(?=--- )/m).filter((p) => p && !p.startsWith("--- /dev/null")).join("");

function Copy({ text, label }: { text: string; label: string }) {
  const [said, setSaid] = useState("");
  const copy = () => navigator.clipboard.writeText(text).then(() => setSaid("Copied"), () => setSaid("Select the text and copy it"));
  return <span className="flex items-center gap-3"><Button look="line" onClick={copy}>{label}</Button><span role="status">{said}</span></span>;
}

export function Review({ r }: { r: PullReview }) {
  const [word, look] = LOOK[r.verdict];
  return (
    <article className="glass overflow-hidden" aria-label="The comment on the pull request">
      <header className="border-b border-line px-5 py-4">
        <p className="heading text-xl [overflow-wrap:anywhere]">{r.title || "Pull request"}</p>
        <p className="text-quiet [overflow-wrap:anywhere]">{r.name}, {r.changed.length} changed {r.changed.length === 1 ? "file" : "files"}</p>
      </header>
      <div className={`flex flex-wrap items-baseline gap-x-5 px-5 py-4 ${look}`}><strong className="heading text-2xl">{word}</strong><span>{r.headline}</span></div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-8 p-5 md:p-7">
        {r.opened.map((d) => (
          <section key={d.address}>
            <h3 className="text-lg"><strong className="code">{d.address}</strong> {d.says}</h3>
            <figure className="mt-3">
              <figcaption className="code rounded-t-2xl bg-ink-2 px-5 py-3 text-white">{d.look.file}, line {d.look.line}</figcaption>
              <pre className="code overflow-x-auto rounded-b-2xl bg-ink py-3 leading-relaxed text-mist" tabIndex={0} aria-label={`Code in ${d.look.file}`}>
                {d.code.lines.map((text, i) => {
                  const n = d.code.first + i, here = n === d.look.line;
                  return <span key={n} className={`block w-max min-w-full pr-4 ${here ? "bg-stop text-white" : ""}`}><span aria-hidden="true" className={`mr-4 inline-block w-12 text-right select-none ${here ? "text-white" : "text-[#8fa79f]"}`}>{n}</span>{text || " "}</span>;
                })}
              </pre>
            </figure>
            <ol className="mt-3 list-decimal pl-6">{d.steps.map((s) => <li key={s}>{s}</li>)}</ol>
            {d.why && <p className="mt-2 text-quiet">{d.why}</p>}
          </section>
        ))}
        {r.risks.length > 0 && <section className="glass p-5 md:p-7"><h3 className="heading text-xl">Worth a look</h3>
          <p className="mt-1 text-quiet">These do not block the change. Jagrith reads the code and can be wrong here.</p>
          <ul>{r.risks.map((x) => <li key={x.kind + x.door} className="mt-4"><p><strong>{RISK[x.kind]}</strong> <span className="code [overflow-wrap:anywhere]">{x.door}</span></p>
            <p className="mt-1">{x.text}</p><p className="mt-1">{x.advice}</p><p className="code mt-1 text-quiet">{x.file}, line {x.line}</p></li>)}</ul></section>}
        {r.unread.length > 0 && <section><h3 className="heading text-lg">Jagrith cannot read this, so it cannot say that the change is safe</h3>
          <ul className="mt-2 list-disc pl-6">{r.unread.map((u) => <li key={u.message + u.file + u.line}>{u.message} {u.file && <span className="code text-quiet">{u.file}:{u.line}</span>}</li>)}</ul></section>}
        {edits(r.patch) && <details open><summary className="flex min-h-11 items-center font-semibold">Suggested fix. {r.fixed ? "A new scan found it closed." : "It closes only part of the problem."}</summary>
          <Patch text={edits(r.patch)} /><p className="mt-2 text-quiet">It also adds moneypath_guards.py, which refuses every payment until its keys are set.</p></details>}
        {r.closed.length > 0 && <p><strong>Closed by this change:</strong> <span className="code">{r.closed.join(", ")}</span></p>}
        {r.existing.length > 0 && <details><summary className="flex min-h-11 items-center font-semibold">Already open before this change: {r.existing.length}. They do not block it</summary>
          <ul className="list-disc pl-6">{r.existing.map((d) => <li key={d.address}><span className="code">{d.address}</span> without {[...d.missing, ...d.unconfirmed].map((g) => WORD[g]).join(", ")}</li>)}</ul></details>}
        {r.notes.map((n) => <p key={n} className="callout">{n}</p>)}
        {r.verdict === "passed" && !r.opened.length && <p>{r.ways} {r.ways === 1 ? "address reaches" : "addresses reach"} money, and this change opens no new one.</p>}
      </div>
    </article>
  );
}

export function PullRequest() {
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [review, setReview] = useState<PullReview | null>(null);
  const turn = useRef(0);
  useEffect(() => () => { turn.current++; }, []);
  const work = async (label: string, run: () => Promise<PullReview>) => {
    const mine = ++turn.current;
    setBusy(label); setError(""); setReview(null);
    try {
      const next = await run();
      if (mine === turn.current) setReview(next);
    } catch (e) {
      if (mine === turn.current) setError((e as Error).message);
    } finally {
      if (mine === turn.current) setBusy("");
    }
  };
  const example = (name: string) => work("Comparing…", () => call(`/review/example/${name}`));
  const send = (e: FormEvent) => { e.preventDefault(); void work("Downloading both versions…", () => call("/review/github", { link })); };
  return (
    <>
    <LivePulls />
    <h2 className="display mt-20 mb-8 text-[clamp(1.9rem,4vw,3rem)]">Or look at one change</h2>
    <div className="grid grid-cols-[minmax(0,1fr)] gap-12 lg:grid-cols-[24rem_minmax(0,1fr)]">
      <div className="grid content-start gap-10">
        <section className="glass p-5 md:p-7">
          <h2 className="heading text-2xl">See an example</h2>
          <p className="mt-2 mb-4 text-quiet">Six small changes to a made-up wallet. Some open a hole.</p>
          <div className="grid gap-3">
            {CHANGES.map(([id, name]) => <Button key={id} look="line" disabled={!!busy} onClick={() => example(id)}>{name}</Button>)}
          </div>
        </section>
        <form onSubmit={send} className="glass p-5 md:p-7">
          <h2 className="heading text-2xl">A public pull request</h2>
          <p className="mt-2 mb-4 text-quiet">Reads both versions from GitHub. It writes nothing there.</p>
          <label className="mb-1 block font-semibold" htmlFor="pull">Pull request link</label>
          <input id="pull" className="min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://github.com/owner/project/pull/12" spellCheck={false} />
          <Button type="submit" className="mt-3 w-full" disabled={!!busy || !link.trim()}>Check this pull request</Button>
        </form>
        <section className="glass p-5 md:p-7">
          <h2 className="heading text-2xl">Do this on every pull request</h2>
          <p className="mt-2 mb-3">Save this in your repository as <span className="code font-semibold">.github/workflows/moneypath.yml</span>. No setup file is needed.</p>
          <Patch text={WORKFLOW} />
          <div className="mt-3"><Copy text={WORKFLOW} label="Copy this file" /></div>
          <p className="mt-3 text-quiet">It can only read your code. It marks the exact line in the pull request and fails the check when a change opens a new way to move money.</p>
        </section>
      </div>
      <div className="min-w-0" aria-live="polite" aria-busy={!!busy}>
        {error && <Problem message={error} />}
        {busy && <p role="status" className="heading py-10 text-xl">{busy}</p>}
        {review && <Review r={review} />}
        {!review && !busy && !error && <p className="border-t border-line pt-4 text-lg text-quiet">Choose an example, or paste a link. The comment that people would see appears here.</p>}
      </div>
    </div>
    </>
  );
}
