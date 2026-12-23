import { useState } from "react";
import { Link } from "react-router-dom";
import { Rise, Rotating } from "../components/motion";
import { Scene } from "../components/scenes";
import { buttonLook, PageHead, Reveal } from "../components/ui";
import { FEATURES, GROUPS, type Group } from "../lib/features";

/** The place to start: what do you want to do? Then every option, in three groups. */
export function Features() {
  const [picked, setPicked] = useState(0);
  const now = FEATURES[picked]!;
  return (
    <>
      <PageHead title="Everything Jagrith can do"><p>Nine options, from finding a hole to approving a payment. Start with what you want, or look at all of them.</p></PageHead>
      <section className="wrap pt-4 md:pt-8" aria-labelledby="want">
        <h2 id="want" className="heading text-3xl">What brings you here?</h2>
        <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[1fr_1.1fr]">
          <div role="group" aria-labelledby="want" className="grid content-start gap-2">{FEATURES.map((f, i) => (
            <button key={f.id} type="button" aria-pressed={i === picked} onClick={() => setPicked(i)} className={`min-h-12 rounded-2xl px-5 py-3 text-left font-semibold transition-colors ${i === picked ? "bg-ink text-white" : "bg-white/70 hover:bg-white"}`}>{f.want}</button>))}</div>
          <div aria-live="polite" className="glass flex flex-col p-6 md:p-8"><p className="text-quiet">Then you want</p><h3 className="display mt-1 text-4xl">{now.name}</h3><p className="mt-3 text-lg">{now.short}.</p>
            <div className="mt-5 mb-6 flex flex-wrap gap-3"><Link to={now.to} className={buttonLook("ink")}>{now.action}</Link><Link to={`/features/${now.id}`} className={buttonLook("line")}>How it works</Link></div>
            <Scene key={now.id} id={now.id} className="flex-1 rounded-3xl!" /></div>
        </div>
      </section>
      {(Object.keys(GROUPS) as Group[]).map((g) => (
        <section key={g} className="wrap pt-20 md:pt-28" aria-labelledby={`group-${g}`}>
          <h2 id={`group-${g}`} className="display text-[clamp(2.4rem,6vw,4.5rem)]"><Rise>{`${g}.`}</Rise></h2><p className="mt-3 max-w-[50ch] text-lg text-quiet">{GROUPS[g]}</p>
          <ul className="mt-8 grid gap-4 md:grid-cols-3">{FEATURES.filter((f) => f.group === g).map((f, i) => (
            <li key={f.id}><Reveal delay={i * 0.07} className="glass flex h-full flex-col p-6 md:p-7">
              <h3 className="heading text-2xl">{f.name}</h3><p className="mt-2 mb-6">{f.short}.</p>
              <p className="mt-auto flex flex-wrap items-center gap-x-5 gap-y-1 font-semibold"><Link to={`/features/${f.id}`} className="inline-flex min-h-11 items-center text-violet-deep underline underline-offset-4">How it works<span className="sr-only">: {f.name}</span></Link><Link to={f.to} className="inline-flex min-h-11 items-center underline underline-offset-4">{f.action}</Link></p>
            </Reveal></li>))}</ul>
        </section>))}
      <section className="wrap pt-24 text-center"><p className="display text-[clamp(1.9rem,4.4vw,3.4rem)]">Not sure? <Rotating words={["Watch the demo.", "Trick the agent.", "Scan a project."]} className="text-violet-deep" /></p>
        <div className="mt-8 flex flex-wrap justify-center gap-3"><Link to="/live-demo" className={buttonLook("ink")}>Watch the demo</Link><Link to="/ai-agents" className={buttonLook("line")}>Trick the agent</Link></div></section>
    </>
  );
}
