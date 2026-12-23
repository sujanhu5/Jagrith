import { useState } from "react";
import { Load, PageHead, Reveal } from "../components/ui";
import { useApi } from "../lib/api";
import { RISK } from "../lib/risks";
import type { OutsideProject, OutsideReply, OutsideRun, ToolRun } from "../lib/types";

const falseSafe = (run: OutsideRun) => run.projects.filter((p) => p.result === "SAFE" && p.expected !== "SAFE").length;
const TOOLS: [string, (run: ToolRun) => string][] = [
  ["Projects given the right answer", ({ total: t }) => `${t.right} of ${t.projects}`],
  ["Unsafe projects called safe", ({ total: t }) => String(t.false_safe)],
  ["AI tools that pay, found", ({ total: t }) => `${t.found} of ${t.doors}`],
  ["Their checks: read right, not proven, read wrong", ({ total: t }) => `${t.checks_right}, ${t.checks_unsure}, ${t.checks_wrong}`],
  ["Harmless tools flagged", ({ total: t }) => String(t.false_alarms)],
];
const ROWS: [string, (r: OutsideRun) => string][] = [
  ["Ways to the money found", ({ total: t }) => `${t.found} of ${t.doors}`],
  ["Login read correctly, of those found", ({ total: t }) => `${t.login_right} of ${t.found}`],
  ["Projects given the right answer", ({ total: t }) => `${t.results_right} of ${t.projects}`],
  ["Unsafe projects called safe", (r) => String(falseSafe(r))],
  ["Extra addresses flagged", ({ total: t }) => String(t.false_alarms)],
];
const FIXED = [
  ["The web handler moves the money itself", "Jagrith only looked for calls to a payout. This caused the false SAFE."],
  ["A login hidden in a type alias", "CurrentUser = Annotated[User, Depends(get_current_user)] was not followed."],
  ["Routers added in a loop", "for router in all_routers: app.include_router(router) left every address unseen."],
  ["Services handed in by a library", "The class behind service: FromDishka[Payer] was not looked up."],
  ["One file it cannot read", "A single broken Terraform file stopped the whole scan. Now the rest is checked and the answer cannot be SAFE."],
  ["Nothing leads to the money", "Finding no route at all used to count as SAFE. Now it is UNKNOWN."],
];

function Project({ p }: { p: OutsideProject }) {
  const right = p.result === p.expected;
  return (
    <li className="grid gap-x-6 gap-y-1 border-t border-line py-4 md:grid-cols-[3rem_1fr_19rem]">
      <span className="code text-quiet">{p.id}</span>
      <span>{p.kind}</span>
      <span className="nums text-[0.95rem]">
        <strong className={right ? "text-go" : "text-stop"}>{p.result === "ERROR" ? "Could not run" : p.result}{right ? "" : `, should be ${p.expected}`}</strong>
        <span className="block">Found {p.found} of {p.doors}. Logins right: {p.login_right}, not sure: {p.login_unsure}, wrong: {p.login_wrong}.</span>
      </span>
    </li>
  );
}

function Body({ data }: { data: OutsideReply }) {
  const runs = [
    { id: "first", name: "First try", detail: "6 projects", run: data.first },
    { id: "today", name: "After the fixes", detail: "same 6 projects", run: data.today },
    { id: "unseen", name: "New code", detail: "3 other projects, first try", run: data.unseen },
    { id: "flask", name: "Flask, first try", detail: "5 projects", run: data.flask },
    { id: "flask_today", name: "Flask, after the fixes", detail: "same 5 projects", run: data.flask_today },
  ];
  const [open, setOpen] = useState("unseen");
  const chosen = runs.find((r) => r.id === open)!;
  const { first, unseen } = data;
  return (
    <div className="wrap py-12 lg:py-20">
      <div className="grid gap-10 md:grid-cols-2 md:gap-16">
        <div>
          <p className="display nums whitespace-nowrap text-[clamp(4rem,10vw,8.5rem)] text-stop">{first.total.found}<span className="text-quiet"> / {first.total.doors}</span></p>
          <p className="heading mt-4 max-w-[26ch] text-2xl">ways to the money found on the first try</p>
          <p className="mt-3 max-w-[46ch]">It also called {falseSafe(first)} unsafe project SAFE, the worst mistake this tool can make.</p>
        </div>
        <div>
          <p className="display nums whitespace-nowrap text-[clamp(4rem,10vw,8.5rem)] text-go">{unseen.total.found}<span className="text-quiet"> / {unseen.total.doors}</span></p>
          <p className="heading mt-4 max-w-[26ch] text-2xl">found in new projects, after fixing the causes</p>
          <p className="mt-3 max-w-[46ch]">The engine was frozen before these were scanned. This is a small test: {unseen.total.projects} projects.</p>
        </div>
      </div>

      <section className="mt-20">
        <h2 className="heading text-3xl">All three runs</h2>
        <div className="glass mt-6 overflow-x-auto px-5 py-2 md:px-7">
          <table className="nums w-full border-collapse text-left text-sm sm:text-base">
            <thead><tr className="align-bottom"><th className="py-3 font-normal text-quiet">Measure</th>
              {runs.slice(0, 3).map((r) => <th key={r.id} className="py-3 pl-3 sm:pl-4"><span className="heading block sm:text-lg">{r.name}</span><span className="hidden font-normal text-quiet sm:block">{r.detail}</span></th>)}</tr></thead>
            <tbody>{ROWS.map(([name, show]) => (
              <tr key={name} className="border-t border-line"><th scope="row" className="py-3 pr-3 font-normal">{name}</th>
                {runs.slice(0, 3).map((r) => <td key={r.id} className="heading py-3 pl-3 sm:pl-4 sm:text-lg">{show(r.run)}</td>)}</tr>))}
            </tbody>
          </table>
        </div>
        <p className="mt-4 max-w-[70ch] text-quiet">The middle column flatters Jagrith, because it was fixed using those six projects. Of its extra addresses, two look real: a doubly encoded slash can slip past a forwarding gateway. The expected answers had missed them and were left as written.</p>
      </section>

      <section className="mt-20 glass p-5 md:p-8">
        <h2 className="heading text-3xl">Then Flask, with no setup at all</h2>
        <div className="mt-4 grid gap-6 md:grid-cols-[auto_1fr] md:gap-12">
          <p className="display nums whitespace-nowrap text-[clamp(3.5rem,8vw,6.5rem)]">{data.flask.total.found}<span className="text-quiet"> / {data.flask.total.doors}</span></p>
          <div className="max-w-[60ch]">
            <p>For the projects above, somebody first wrote down which functions move money. For these {data.flask.total.projects}, Jagrith had to find them by itself, and this is its first try. It called {falseSafe(data.flask)} unsafe projects safe, and flagged {data.flask.total.false_alarms} addresses too many.</p>
            <p className="mt-3">The one it missed was written in Spanish: saldo, monto, transferencia. After fixing the causes it finds {data.flask_today.total.found} of {data.flask_today.total.doors}, with {data.flask_today.total.false_alarms} too many. That second number flatters it.</p>
          </div>
        </div>
      </section>

      <section className="mt-20">
        <h2 className="heading text-3xl">Then two harder questions</h2>
        <p className="mt-4 max-w-[70ch]">A login, a limit and an approval do not say whose money is spent, or whether two requests at once can spend it twice. Jagrith looked for both in all fourteen projects.</p>
        <div className="glass mt-6 overflow-x-auto px-5 py-2 md:px-7"><table className="nums w-full border-collapse text-left text-sm sm:text-base">
          <thead><tr className="align-bottom"><th className="py-3 font-normal text-quiet">Mistake</th><th className="heading py-3 pl-3 sm:text-lg">First try</th><th className="heading py-3 pl-3 sm:text-lg">After the fixes</th></tr></thead>
          <tbody>{(["owner", "twice"] as const).map((kind) => (
            <tr key={kind} className="border-t border-line"><th scope="row" className="py-3 pr-3 font-normal">{RISK[kind]}</th>
              {[data.risks, data.risks_today].map((run, i) => { const n = run.total[kind]; return <td key={i} className="py-3 pl-3"><span className="heading block sm:text-lg">{n.found} of {n.real} found</span><span className="text-quiet">False alarms: {n.false_alarms}</span></td>; })}</tr>))}
          </tbody>
        </table></div>
        <p className="mt-4 max-w-[70ch] text-quiet">The first try is the fair number. The second flatters Jagrith, because it was fixed using these projects. It still misses calls that pass through several services, refunds that are tracked by a status, and money sent out before the balance changes. That is why these findings warn and never block, and why an empty list proves nothing.</p>
      </section>

      <section className="mt-20">
        <h2 className="heading text-3xl">Then the tools of AI agents</h2>
        <p className="mt-4 max-w-[70ch]">Six projects that let an AI handle refunds or transfers. The first try got none of them right. It called no unsafe project safe, but it told careful projects that they had no checks at all.</p>
        <div className="glass mt-6 overflow-x-auto px-5 py-2 md:px-7"><table className="nums w-full border-collapse text-left text-sm sm:text-base">
          <thead><tr className="align-bottom"><th className="py-3 font-normal text-quiet">Measure</th><th className="heading py-3 pl-3 sm:text-lg">First try</th><th className="heading py-3 pl-3 sm:text-lg">After the fixes</th></tr></thead>
          <tbody>{TOOLS.map(([name, show]) => (
            <tr key={name} className="border-t border-line"><th scope="row" className="py-3 pr-3 font-normal">{name}</th>
              {[data.tools, data.tools_today].map((run, i) => <td key={i} className="heading py-3 pl-3 sm:text-lg">{show(run)}</td>)}</tr>))}
          </tbody>
        </table></div>
        <p className="mt-4 max-w-[70ch] text-quiet">The first try is the fair number. Three of these projects hold large refunds back for a person, in ways that Jagrith cannot prove. It now says "not proven", which still stops a change, and that counts as wrong here. One project hands over 69 tools from a table. Jagrith can follow that now, and finds two of the three that pay, but it also flags two harmless ones.</p>
      </section>

      <section className="mt-20">
        <h2 className="heading text-3xl">Project by project</h2>
        <div role="group" aria-label="Choose a run" className="mt-6 flex flex-wrap gap-2">
          {runs.map((r) => (
            <button key={r.id} type="button" aria-pressed={r.id === open} onClick={() => setOpen(r.id)}
              className={`min-h-11 rounded-full border border-ink/60 px-5 font-semibold transition-colors ${r.id === open ? "bg-ink text-white" : "hover:bg-sheet"}`}>{r.name}</button>
          ))}
        </div>
        <ul aria-live="polite" className="mt-6">{chosen.run.projects.map((p) => <Project key={p.id} p={p} />)}</ul>
        <p className="mt-4 max-w-[70ch] text-quiet">UNKNOWN still blocks a change. In project I the route runs through an nginx server whose settings Jagrith does not read. Names are left out on purpose. These are other people's projects, and it would be unfair to list their weak spots in public.</p>
      </section>

      <Reveal className="mt-20">
        <h2 className="heading text-3xl">What it could not read, and now can</h2>
        <ul className="mt-6">{FIXED.map(([name, text]) => (
          <li key={name} className="grid gap-1 border-t border-line py-4 md:grid-cols-[1fr_1.6fr] md:gap-8"><strong>{name}</strong><span className="[overflow-wrap:anywhere]">{text}</span></li>))}
        </ul>
      </Reveal>

      <section className="mt-20">
        <h2 className="heading text-3xl">What this does not prove</h2>
        <ul className="mt-6 max-w-[72ch]">
          {["That it works on a real payment company's code. Most of these are small learning projects.",
            "That the expected answers are perfect. The builder of Jagrith wrote them by reading the code. They were sealed with a fingerprint in Git before each first scan.",
            "That approvals are judged well here. None of the projects was set up with an approval step, so all of them were expected to be UNSAFE.",
            "That the guesses are always right. Jagrith finds the functions that move money by their names and code, so look at the list.",
            "The one login it read wrongly is still wrong: a login that is optional in one place and required in another."].map((t) => <li key={t} className="border-t border-line py-4">{t}</li>)}
        </ul>
      </section>
    </div>
  );
}

export function Outside() {
  const { loaded, reload } = useApi<OutsideReply>("/outside");
  return (
    <>
      <PageHead title="Tried on other people's code."><p>Twenty public projects from GitHub that handle money. Jagrith read their code and never ran it. The first try went badly, and that was the useful part.</p></PageHead>
      {loaded.state === "ready" ? <Body data={loaded.data} /> : <div className="wrap py-10"><Load loaded={loaded} reload={reload} what="the outside tests">{() => null}</Load></div>}
    </>
  );
}
