import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

// One switch for everything on the site that moves by itself. People who ask for less motion start with it off.
let moving = typeof window === "undefined" || !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const listeners = new Set<() => void>();
const watch = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
export const useMoving = () => useSyncExternalStore(watch, () => moving);
export const setMoving = (next: boolean) => { moving = next; listeners.forEach((f) => f()); };

export function MotionSwitch({ className = "" }: { className?: string }) {
  const on = useMoving();
  return (
    <button type="button" onClick={() => setMoving(!on)} className={`inline-flex min-h-9 items-center gap-2 rounded-full px-3.5 text-[0.95rem] font-semibold transition-colors ${className}`}>
      <svg viewBox="0 0 12 12" className="size-3" aria-hidden="true">{on ? <path d="M2 1h3v10H2zM7 1h3v10H7z" fill="currentColor" /> : <path d="M2 .8 11 6 2 11.2z" fill="currentColor" />}</svg>
      {on ? "Pause movement" : "Play movement"}
    </button>
  );
}

/** Is it on the screen? Without the browser's help the answer is yes, so nothing stays hidden. */
export function useSeen<T extends Element>(once = false) {
  const box = useRef<T>(null);
  const [seen, setSeen] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (!box.current || typeof IntersectionObserver === "undefined") return;
    const eye = new IntersectionObserver(([e]) => { if (e!.isIntersecting || !once) setSeen(e!.isIntersecting); if (e!.isIntersecting && once) eye.disconnect(); }, { threshold: 0.2 });
    eye.observe(box.current);
    return () => eye.disconnect();
  }, [once]);
  return [box, seen] as const;
}

/** Counts 0, 1, 2 ... last, waits, and starts again. Stands on the last step when nothing should move. */
export function useSteps(last: number, ms: number, run: boolean) {
  const on = useMoving();
  const [step, setStep] = useState(on ? 0 : last);
  useEffect(() => { if (!on) setStep(last); }, [on, last]);
  useEffect(() => {
    if (!on || !run) return;
    const timer = setTimeout(() => setStep((s) => (s >= last ? 0 : s + 1)), step >= last ? ms * 3.2 : ms);
    return () => clearTimeout(timer);
  }, [on, run, step, last, ms]);
  return step;
}

/** One phrase after another, in the same place. Screen readers get all of them once, as a plain sentence. */
export function Rotating({ words, className = "" }: { words: string[]; className?: string }) {
  const on = useMoving();
  const [at, setAt] = useState(0);
  useEffect(() => {
    if (!on) return;
    const timer = setInterval(() => setAt((n) => (n + 1) % words.length), 2600);
    return () => clearInterval(timer);
  }, [on, words.length]);
  return (
    <>
      <span className="sr-only">{words.length > 1 ? `${words.slice(0, -1).join(", ")} or ${words[words.length - 1]}` : words[0]}</span>
      <span aria-hidden="true" className={`relative -mx-[0.08em] -mb-[0.14em] inline-grid overflow-hidden px-[0.08em] align-bottom ${className}`}>
        {words.map((w, i) => (
          <span key={w} className="col-start-1 row-start-1 pb-[0.14em] transition-[transform,opacity] duration-700 ease-[cubic-bezier(0.16,1,0.3,1)]"
            style={{ transform: `translateY(${i === at ? 0 : i === (at + words.length - 1) % words.length ? -105 : 105}%)`, opacity: i === at ? 1 : 0 }}>{w}</span>))}
      </span>
    </>
  );
}

/** A headline whose words rise into place, one after the other. */
export function Rise({ children }: { children: string }) {
  const [box, seen] = useSeen<HTMLSpanElement>(true);
  const on = useMoving();
  return (
    <span ref={box}>{children.split(" ").map((w, i) => (
      <span key={i}>{i > 0 && " "}<span className="-mx-[0.08em] -mb-[0.14em] inline-block overflow-hidden px-[0.08em] pb-[0.14em] align-bottom"><span className="inline-block transition-transform duration-700 ease-[cubic-bezier(0.16,1,0.3,1)]"
        style={{ transform: seen || !on ? "none" : "translateY(105%)", transitionDelay: `${i * 55}ms` }}>{w}</span></span></span>))}
    </span>
  );
}

/** A band of words that runs along. The second copy closes the gap and is hidden from screen readers. */
export function Band({ items, label }: { items: string[]; label: string }) {
  const on = useMoving();
  const row = (copy: boolean) => (
    <ul aria-hidden={copy || undefined} aria-label={copy ? undefined : label} className="flex shrink-0 items-center gap-3 pr-3">
      {items.map((i) => <li key={i} className="glass rounded-full! px-5 py-2.5 font-semibold whitespace-nowrap">{i}</li>)}
    </ul>
  );
  return <div className={`band overflow-hidden py-6 ${on ? "" : "band-still"}`}><div className="band-row flex w-max">{row(false)}{on && row(true)}</div></div>;
}

/** Counts up to a number when it comes into view. */
export function Count({ to, before = "", after = "" }: { to: number; before?: string; after?: string }) {
  const [box, seen] = useSeen<HTMLSpanElement>(true);
  const on = useMoving();
  const [now, setNow] = useState(on ? 0 : to);
  useEffect(() => {
    if (!on) { setNow(to); return; }
    if (!seen) return;
    const start = performance.now();
    let frame = requestAnimationFrame(function tick(t) {
      const part = Math.min(1, (t - start) / 1100);
      setNow(Math.round(to * (1 - (1 - part) ** 3)));
      if (part < 1) frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [seen, on, to]);
  return <span ref={box} className="nums"><span className="sr-only">{before}{to}{after}</span><span aria-hidden="true">{before}{now}{after}</span></span>;
}

/** Appears at a step of a scene. Its place is kept from the start, so nothing jumps. */
export function At({ step, at, until = 99, from = "up", className = "", children }: { step: number; at: number; until?: number; from?: "up" | "left" | "right" | "none"; className?: string; children: ReactNode }) {
  const here = step >= at && step < until;
  const shift = { up: "translateY(14px)", left: "translateX(-22px)", right: "translateX(22px)", none: "none" }[from];
  return <div className={`transition-[transform,opacity] duration-500 ease-out ${className}`} style={{ opacity: here ? 1 : 0, transform: here ? "none" : shift }}>{children}</div>;
}
