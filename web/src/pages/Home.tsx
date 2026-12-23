import { Link } from "react-router-dom";
import { Hero } from "../components/Hero";
import { buttonLook, Load, Problem, Reveal } from "../components/ui";
import { useApi } from "../lib/api";
import { percent } from "../lib/format";
import type { DemoStart, Results, ScanReply } from "../lib/types";
import { useEffect, useState } from "react";
import { call } from "../lib/api";

const EXAMPLE = "test-server-live";

function LiveExample() {
  const { loaded, reload } = useApi<DemoStart>("/demo?system=compose");
  const [scan, setScan] = useState<ScanReply | null>(null);
  const [failed, setFailed] = useState("");
  useEffect(() => {
    if (loaded.state !== "ready") return;
    let current = true;
    setFailed("");
    call<ScanReply>("/demo/scan", { system: "compose", change_ids: [EXAMPLE] }).then(
      (s) => current && setScan(s), (e: Error) => current && setFailed(e.message));
    return () => { current = false; };
  }, [loaded]);
  return (
    <div className="min-h-[34rem] min-[900px]:min-h-[30rem]">
      <Load loaded={loaded} reload={reload} what="the live example" onInk>
        {(demo) => {
          const change = demo.changes.find((c) => c.id === EXAMPLE);
          const approved = demo.baseline.report.protected_routes[0];
          if (failed) return <Problem message={`The example scan failed. ${failed}`} onRetry={reload} onInk />;
          if (!scan) return <p role="status" className="py-10 text-mist">Scanning the example…</p>;
          if (!change || !approved || !scan.report.new_routes?.length) return <Problem message="The example has no route to show." onInk />;
          return <Hero change={change} scan={scan} approved={approved} />;
        }}
      </Load>
    </div>
  );
}

const STEPS = [
  ["Read", "MoneyPath reads your Kubernetes, Docker Compose, Terraform, FastAPI and Flask files. It never runs them."],
  ["Connect", "It joins them into one map: who can reach which service, with which key, and which code sends money."],
  ["Prove", "A check called require_approval is not trusted for its name. The code has to be able to say no, every time, and it has to ask about the payout that is really sent."],
  ["Block", "If a route to a payout lacks login, limit or approval, the change fails, with the file and line to look at."],
];

function Numbers() {
  const { loaded, reload } = useApi<Results>("/results");
  return (
    <Load loaded={loaded} reload={reload} what="the benchmark numbers">
      {(r) => {
        const part = r.round2_first_run ?? r.splits.round2;
        const { engine: a, baseline: b } = part;
        return (
          <div className="grid gap-10 lg:grid-cols-[1.25fr_1fr] lg:items-end">
            <div>
              <p className="display nums whitespace-nowrap text-[clamp(4rem,11vw,9.5rem)]">{a.caught}<span className="text-quiet"> / {a.unsafe_cases}</span></p>
              <p className="heading mt-4 max-w-[26ch] text-2xl">unsafe changes caught, on cases the engine had never seen</p>
            </div>
            <div>
              <dl className="nums">
                {[["A checker that looks at one setting at a time", `${b.caught} / ${b.unsafe_cases}`],
                  ["Safe changes MoneyPath blocked by mistake", `${a.wrongly_blocked} / ${a.safe_cases}`],
                  ["Precision", percent(a.precision)], ["Typical scan time", `${Math.round(a.median_ms)} ms`]].map(([k, v]) => (
                    <div key={k} className="flex items-baseline justify-between gap-6 border-t border-line py-3"><dt>{k}</dt><dd className="heading text-xl whitespace-nowrap">{v}</dd></div>
                ))}
              </dl>
              <p className="mt-4 text-quiet">{r.warning}</p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Link to="/results" className={buttonLook("line")}>See what it missed</Link>
                <Link to="/outside-code" className={buttonLook("line")}>See it on other people's code</Link>
              </div>
            </div>
          </div>
        );
      }}
    </Load>
  );
}

export function Home() {
  return (
    <>
      <section className="on-ink bg-ink text-white">
        <div className="wrap pt-14 pb-16 md:pt-24">
          <h1 className="display max-w-[15ch] text-[clamp(2.75rem,8.6vw,7.5rem)]">Can money leave without a yes?</h1>
          <div className="mt-8 grid gap-8 md:grid-cols-[1fr_auto] md:items-end">
            <p className="max-w-[54ch] text-lg text-mist md:text-xl">MoneyPath checks each code or settings change for one thing: a new route to a payout that skips login, amount limit or approval. If it finds one, it blocks the change and shows the exact route.</p>
            <div className="flex flex-wrap gap-3">
              <Link to="/check" className={buttonLook("gold")}>Check your own code</Link>
              <Link to="/live-demo" className={buttonLook("lineOnInk")}>Watch the demo</Link>
            </div>
          </div>
          <div className="mt-14 md:mt-20"><LiveExample /></div>
        </div>
      </section>
      <section className="wrap py-20 md:py-32">
        <Reveal><h2 className="display max-w-[17ch] text-[clamp(2rem,5vw,4rem)]">Two harmless settings can add up to an open door</h2></Reveal>
        <ol className="mt-12 md:mt-20">
          {STEPS.map(([name, text], i) => (
            <li key={name}><Reveal className="group grid gap-2 border-t border-ink py-7 md:grid-cols-[5rem_1fr_1.6fr] md:items-baseline md:gap-8 md:py-9">
              <span className="nums text-quiet">{i + 1}</span>
              <h3 className="display text-4xl transition-transform duration-300 group-hover:translate-x-2 md:text-5xl">{name}</h3>
              <p className="max-w-[52ch] text-lg">{text}</p>
            </Reveal></li>
          ))}
        </ol>
      </section>
      <section className="bg-sheet py-20 md:py-32">
        <div className="wrap"><Reveal><Numbers /></Reveal></div>
      </section>
      <section className="bg-gold py-16 md:py-24">
        <div className="wrap flex flex-wrap items-end justify-between gap-8">
          <h2 className="display max-w-[16ch] text-[clamp(2rem,5vw,4rem)]">And if someone gets through anyway?</h2>
          <div className="max-w-[44ch]">
            <p className="text-lg">Then the payment itself has to prove it was approved. Ordinary payments get a signed yes at once, and unusual ones wait for a person. Each yes fits one exact payment.</p>
            <Link to="/approvals" className={`${buttonLook("ink")} mt-5`}>Open the approval desk</Link>
          </div>
        </div>
      </section>
    </>
  );
}
