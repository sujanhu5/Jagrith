import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Rise, Rotating, useMoving, useSeen } from "../components/motion";
import { Scene } from "../components/scenes";
import { buttonLook, Reveal } from "../components/ui";
import { featureOf, FEATURES, type Feature } from "../lib/features";

/** The steps, one after another. The line fills by itself until somebody picks a step. */
function Steps({ f }: { f: Feature }) {
  const [at, setAt] = useState(0);
  const [tour, setTour] = useState(true);
  const [box, seen] = useSeen<HTMLOListElement>();
  const on = useMoving();
  useEffect(() => {
    if (!on || !tour || !seen) return;
    const timer = setTimeout(() => setAt((n) => (n + 1) % f.steps.length), 4200);
    return () => clearTimeout(timer);
  }, [on, tour, seen, at, f.steps.length]);
  return (
    <ol ref={box} className="relative mt-10">
      {f.steps.map(([name, text], i) => (
        <li key={name} className="relative grid grid-cols-[2.8rem_1fr] gap-4 py-2 md:gap-7">
          {i < f.steps.length - 1 && <span aria-hidden="true" className="absolute top-10 -bottom-6 left-[1.4rem] w-1 -translate-x-1/2 bg-white"><span className="block w-full bg-violet transition-[height] duration-700" style={{ height: i < at ? "100%" : "0%" }} /></span>}
          <span aria-hidden="true" className={`nums z-10 mt-3 grid size-11 place-items-center rounded-full font-semibold transition-colors duration-500 ${i <= at ? "bg-ink text-white" : "bg-white text-ink"}`}>{i + 1}</span>
          <div onPointerEnter={(e) => { if (e.pointerType === "mouse") { setAt(i); setTour(false); } }} className={`rounded-3xl p-5 transition-[background-color,box-shadow] duration-500 md:p-6 ${i === at ? "bg-white shadow-glass" : ""}`}>
            <h3 className="heading text-xl md:text-2xl">{name}</h3><p className="mt-2 max-w-[62ch]">{text}</p></div>
        </li>))}
    </ol>
  );
}

export function FeaturePage() {
  const { id } = useParams();
  const f = featureOf(id);
  useEffect(() => { document.title = f ? `${f.name} | Jagrith` : "Jagrith"; }, [f]);
  if (!f) return <div className="wrap py-24 text-center"><h1 className="display text-5xl">There is no such option</h1><Link to="/features" className={`${buttonLook("ink")} mt-8`}>See all options</Link></div>;
  const place = FEATURES.indexOf(f), next = FEATURES[(place + 1) % FEATURES.length]!, before = FEATURES[(place + FEATURES.length - 1) % FEATURES.length]!;
  return (
    <article key={f.id}>
      <header className="wrap grid grid-cols-[minmax(0,1fr)] items-center gap-10 pt-10 pb-6 md:pt-14 lg:grid-cols-[1.05fr_1fr] lg:gap-14">
        <div>
          <nav aria-label="Where you are" className="text-quiet"><Link to="/features" className="inline-flex min-h-9 items-center underline underline-offset-4 hover:text-ink">All options</Link> <span aria-hidden="true">/</span> {f.group} <span aria-hidden="true">/</span> <span className="text-ink">{f.name}</span></nav>
          <h1 tabIndex={-1} className="display mt-4 text-[clamp(2.5rem,5.6vw,4.6rem)] outline-none">{f.title} <Rotating words={f.words} className="text-violet-deep" /></h1>
          <p className="mt-6 max-w-[54ch] text-lg text-quiet">{f.lead}</p>
          <div className="mt-8 flex flex-wrap gap-3"><Link to={f.to} className={buttonLook("ink")}>{f.action}</Link><a href="#steps" onClick={(e) => { e.preventDefault(); document.getElementById("steps")?.scrollIntoView({ behavior: "smooth" }); }} className={buttonLook("line")}>How it works</a></div>
        </div>
        <Scene id={f.id} className="min-h-[29rem]" />
      </header>
      <section id="steps" className="wrap scroll-mt-28 pt-20 md:pt-28"><h2 className="display text-[clamp(2.1rem,4.8vw,3.75rem)]"><Rise>How it works</Rise></h2><Steps f={f} /></section>
      <section className="wrap pt-20 md:pt-28"><h2 className="display text-[clamp(2.1rem,4.8vw,3.75rem)]"><Rise>What you get</Rise></h2>
        <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{f.get.map(([name, text], i) => <li key={name}><Reveal delay={i * 0.07} className="glass h-full p-6"><h3 className="heading text-xl">{name}</h3><p className="mt-2">{text}</p></Reveal></li>)}</ul></section>
      <section className="px-3 pt-20 md:px-5 md:pt-28"><div className="stage on-ink mx-auto max-w-[84rem] px-6 py-14 md:px-14 md:py-20">
        <p className="font-semibold text-mint">An example</p><h2 className="display mt-2 max-w-[20ch] text-[clamp(2rem,4.8vw,3.75rem)]"><Rise>{f.story.title}</Rise></h2>
        <ol className="mt-10 grid gap-5 md:grid-cols-3">{f.story.text.map((t, i) => <li key={t}><Reveal delay={i * 0.14} className="glass-dark h-full p-6"><span className="nums heading text-3xl text-violet">{i + 1}</span><p className="mt-3 text-lg">{t}</p></Reveal></li>)}</ol></div></section>
      <section className="wrap grid grid-cols-[minmax(0,1fr)] gap-12 pt-20 md:pt-28 lg:grid-cols-2">
        <div><h2 className="heading text-3xl">What it cannot do</h2><p className="mt-2 text-quiet">You should know this before you rely on it.</p><ul className="mt-5 grid gap-3">{f.limits.map((t) => <li key={t} className="callout">{t}</li>)}</ul></div>
        <div><h2 className="heading text-3xl">Questions</h2><p className="mt-2 text-quiet">The ones people ask first.</p><div className="mt-5 grid gap-3">{f.ask.map(([q, a]) => <details key={q} className="glass px-6"><summary className="heading flex min-h-14 items-center py-3 text-lg">{q}</summary><p className="pb-5">{a}</p></details>)}</div></div>
      </section>
      <nav aria-label="More options" className="wrap grid gap-4 pt-20 md:grid-cols-[1fr_1.6fr] md:pt-28">
        <Link to={`/features/${before.id}`} className="glass group p-6 transition-transform duration-300 hover:-translate-y-1 md:p-8"><span className="text-quiet">Before this</span><span className="heading mt-1 block text-2xl">{before.name}</span></Link>
        <Link to={`/features/${next.id}`} className="group rounded-3xl bg-violet p-6 transition-transform duration-300 hover:-translate-y-1 md:p-8"><span>Next option</span><span className="display mt-1 block text-4xl md:text-5xl">{next.name}</span><span className="mt-3 block">{next.short}</span></Link>
      </nav>
    </article>
  );
}
