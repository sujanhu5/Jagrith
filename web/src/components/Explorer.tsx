import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { FEATURES } from "../lib/features";
import { useMoving, useSeen } from "./motion";
import { Scene } from "./scenes";
import { buttonLook } from "./ui";

/** All options as stations on a line. A light travels along it, and whoever picks a station stops the tour. */
export function Explorer() {
  const [at, setAt] = useState(0);
  const [tour, setTour] = useState(true);
  const [box, seen] = useSeen<HTMLDivElement>();
  const on = useMoving();
  useEffect(() => {
    if (!on || !tour || !seen) return;
    const timer = setTimeout(() => setAt((n) => (n + 1) % FEATURES.length), 9000);
    return () => clearTimeout(timer);
  }, [on, tour, seen, at]);
  const now = FEATURES[at]!;
  const pick = (i: number) => { setAt((i + FEATURES.length) % FEATURES.length); setTour(false); };
  return (
    <div ref={box}>
      <div role="group" aria-label="Everything Jagrith can do" className="relative grid grid-cols-3 gap-y-5 lg:grid-cols-9">
        <span aria-hidden="true" className="absolute top-[0.8rem] right-[5.5%] left-[5.5%] hidden h-1 rounded-full bg-white lg:block"><span className="block h-full rounded-full bg-linear-to-r from-violet to-mint transition-[width] duration-700 ease-in-out" style={{ width: `${(at / (FEATURES.length - 1)) * 100}%` }} /></span>
        {FEATURES.map((f, i) => (
          <button key={f.id} type="button" aria-pressed={i === at} onClick={() => pick(i)} className="group relative flex flex-col items-center gap-2 rounded-2xl px-1 pb-1 text-center">
            <span aria-hidden="true" className={`grid size-7 place-items-center rounded-full border-4 transition-[transform,background-color,border-color] duration-500 ${i === at ? "scale-125 border-ink bg-mint" : i < at ? "border-white bg-violet" : "border-white bg-[#d6cbf5] group-hover:bg-violet"}`} />
            <span className={`text-[0.95rem] leading-tight transition-colors ${i === at ? "font-semibold" : "text-quiet group-hover:text-ink"}`}>{f.name}</span>
          </button>))}
      </div>
      <div className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[1fr_1.15fr]">
        <div className="glass flex flex-col p-6 md:p-10">
          <div key={now.id} className="rise flex-1"><p className="font-semibold text-violet-deep">{now.group}</p>
            <h3 className="display mt-2 text-[clamp(1.9rem,3.6vw,3rem)]">{now.name}</h3><p className="mt-5 text-lg">{now.lead}</p>
            <div className="mt-8 flex flex-wrap gap-3"><Link to={`/features/${now.id}`} className={buttonLook("ink")}>How it works</Link><Link to={now.to} className={buttonLook("line")}>{now.action}</Link></div></div>
          <div className="mt-8 flex items-center justify-between border-t border-line pt-4"><span className="nums text-quiet">{at + 1} of {FEATURES.length}</span>
            <span className="flex gap-2">{([["Previous", -1, "M9 2 3 8l6 6"], ["Next", 1, "M5 2l6 6-6 6"]] as const).map(([name, d, path]) => <button key={name} type="button" aria-label={`${name} option`} onClick={() => pick(at + d)} className="grid size-11 place-items-center rounded-full bg-white transition-colors hover:bg-violet"><svg viewBox="0 0 14 16" className="size-4" aria-hidden="true"><path d={path} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg></button>)}</span></div>
        </div>
        <Scene key={now.id} id={now.id} className="min-h-[27rem]" />
      </div>
    </div>
  );
}
