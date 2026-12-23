import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { FEATURES } from "../lib/features";
import { useMoving, useSeen } from "./motion";
import { PLAYS, Scene } from "./scenes";
import { buttonLook } from "./ui";

const MANY = FEATURES.length;
/** Long enough for the scene of this option to play once, and to be read. */
const stay = (i: number) => { const p = PLAYS[FEATURES[i]!.id]!; return Math.max(7500, p.last * p.ms + 3400); };
/** How far a card is from the middle, the short way round: -1 is the one before, 1 is the next. */
const away = (i: number, at: number) => { const d = (i - at + MANY) % MANY; return d > MANY / 2 ? d - MANY : d; };

/** All options as cards that come from the right, stand in the middle and leave behind on the left. It goes round for ever. */
export function Explorer() {
  const [at, setAt] = useState(0);
  const [box, seen] = useSeen<HTMLDivElement>();
  const reading = useRef(false); // somebody is inside with the keyboard: do not take the card away from them
  const on = useMoving();
  useEffect(() => {
    if (!on || !seen) return;
    let timer: ReturnType<typeof setTimeout>;
    const wait = (ms: number) => { timer = setTimeout(() => (reading.current ? wait(1500) : setAt((n) => (n + 1) % MANY)), ms); };
    wait(stay(at));
    return () => clearTimeout(timer);
  }, [on, seen, at]);
  const go = (i: number) => setAt((i + MANY) % MANY);
  return (
    <div ref={box} onFocus={(e) => { reading.current = (e.target as Element).matches(":focus-visible"); }} onBlur={() => { reading.current = false; }}>
      <div role="group" aria-label="Everything Jagrith can do" className="wrap">
        <div className="relative grid grid-cols-9 lg:gap-y-5">
          <span aria-hidden="true" className="absolute top-[0.8rem] right-[5.5%] left-[5.5%] h-1 rounded-full bg-white"><span className="block h-full rounded-full bg-linear-to-r from-violet to-mint transition-[width] duration-1000 ease-in-out" style={{ width: `${(at / (MANY - 1)) * 100}%` }} /></span>
          {FEATURES.map((f, i) => (
            <button key={f.id} type="button" aria-pressed={i === at} onClick={() => go(i)} className="group relative flex min-h-11 flex-col items-center gap-2 rounded-2xl px-0.5 pb-1 text-center">
              <span aria-hidden="true" className={`grid size-7 place-items-center rounded-full border-4 transition-[transform,background-color,border-color] duration-700 ${i === at ? "scale-125 border-ink bg-mint" : i < at ? "border-white bg-violet" : "border-white bg-[#d6cbf5] group-hover:bg-violet"}`} />
              <span className={`text-[0.95rem] leading-tight transition-colors max-lg:sr-only ${i === at ? "font-semibold" : "text-quiet group-hover:text-ink"}`}>{f.name}</span>
            </button>))}
        </div>
      </div>
      <div role="group" aria-roledescription="carousel" aria-label="Options, one after another" className="relative mt-8 grid justify-items-center overflow-x-clip py-6">
        {FEATURES.map((f, i) => {
          const d = away(i, at), main = d === 0, side = Math.abs(d) === 1;
          // The cards stay solid and only fade under a veil, so that two texts never mix on the way.
          const veil = <span aria-hidden="true" className="pointer-events-none absolute inset-0 z-10 bg-[#ebe6fb] transition-opacity duration-[1200ms]" style={{ opacity: main ? 0 : 0.72 }} />;
          return (
            <div key={f.id} aria-hidden={!main || undefined} className="card-lane col-start-1 row-start-1 flex w-[min(68rem,86vw)] transition-[transform,opacity] duration-[1500ms] ease-[cubic-bezier(0.45,0,0.15,1)]"
              style={{ transform: `translateX(${main ? 0 : side ? d * 62 : Math.sign(d) * 104}%) scale(${main ? 1 : side ? 0.82 : 0.68})`, opacity: main || side ? 1 : 0, zIndex: main ? 3 : side ? 2 : 1, pointerEvents: main || side ? undefined : "none" }}>
              <div inert={!main} className="relative grid w-full grid-cols-[minmax(0,1fr)] grid-rows-[auto_1fr] gap-4 lg:grid-cols-[1fr_1.1fr] lg:grid-rows-1">
                <div className="relative flex flex-col overflow-hidden rounded-[2rem] bg-white p-6 shadow-glass md:p-10">
                  {veil}
                  <p className="flex items-baseline justify-between font-semibold text-violet-deep"><span>{f.group}</span><span className="nums font-normal text-quiet">{i + 1} of {MANY}</span></p>
                  <h3 className="display mt-2 text-[clamp(1.9rem,3.4vw,2.9rem)]">{f.name}</h3><p className="mt-5 text-lg">{f.lead}</p>
                  <div className="mt-auto flex flex-wrap gap-3 pt-8"><Link to={`/features/${f.id}`} className={buttonLook("ink")}>How it works</Link><Link to={f.to} className={buttonLook("line")}>{f.action}</Link></div>
                </div>
                <div className="relative grid overflow-hidden rounded-[2rem]"><Scene id={f.id} run={main} className="min-h-[27rem]" />{veil}</div>
              </div>
              {side && <button type="button" tabIndex={-1} aria-label={f.name} onClick={() => go(i)} className="absolute inset-0 rounded-3xl" />}
            </div>);
        })}
      </div>
      <div className="flex justify-center gap-3">{([["Previous", -1, "M9 2 3 8l6 6"], ["Next", 1, "M5 2l6 6-6 6"]] as const).map(([name, d, path]) => <button key={name} type="button" aria-label={`${name} option`} onClick={() => go(at + d)} className="grid size-12 place-items-center rounded-full bg-white shadow-glass transition-colors hover:bg-violet"><svg viewBox="0 0 14 16" className="size-4" aria-hidden="true"><path d={path} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg></button>)}</div>
    </div>
  );
}
