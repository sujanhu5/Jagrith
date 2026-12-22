import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { useEffect, useMemo, useState } from "react";
import { GUARDS } from "../lib/format";
import { stations } from "../lib/graph";
import type { Change, Route, ScanReply } from "../lib/types";
import { useWide } from "./useWide";

type Point = [number, number];
type Place = "internet" | "gateway" | "test" | "sandbox" | "live" | "money";

const WIDE: Record<Place, Point> = {
  internet: [70, 210], gateway: [400, 90], test: [400, 330], sandbox: [810, 330], live: [810, 90], money: [1110, 90],
};
const TALL: Record<Place, Point> = {
  internet: [170, 40], gateway: [80, 170], test: [238, 170], sandbox: [238, 390], live: [80, 390], money: [80, 510],
};
const line = (...points: Point[]) => `M${points.map((p) => p.join(" ")).join("L")}`;
const mid = (a: Point, b: Point, t = 0.5): Point => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

/** The main picture. Names, lines and the fix all come from a real scan of the PayNest demo. */
export function Hero({ change, scan, approved }: { change: Change; scan: ScanReply; approved: Route }) {
  const still = useReducedMotion() ?? false;
  const wide = useWide(900);
  const at = wide ? WIDE : TALL;
  const route = scan.report.new_routes![0]!;
  const names = useMemo(() => stations(route), [route]);
  const guards = approved.steps.flatMap((s) => s.guards_confirmed);
  const checks = Object.keys(GUARDS).filter((g) => guards.includes(g));
  const [, entry, target, end] = names;

  const phases = useMemo(() => [
    { name: "Before", text: `Payouts go through ${stations(approved)[1]}, which checks login, limit and approval. ${entry} only reaches the sandbox.` },
    { name: "One line changes", text: `${change.file}, line ${change.line}: ${change.after}` },
    { name: "Step 1", text: route.steps[1]!.text },
    { name: "Step 2", text: route.steps[3]!.text },
    { name: "Step 3", text: `${route.steps[4]!.text} ${route.summary}` },
    { name: "Blocked", text: `MoneyPath blocks the change. ${scan.fix?.verified ? "It tried this fix on a copy and scanned again: " : "Suggested fix: "}${scan.fix?.description ?? route.advice}` },
  ], [approved, change, entry, route, scan]);

  const last = phases.length - 1;
  const [phase, setPhase] = useState(still ? last : 0);
  const [playing, setPlaying] = useState(!still);
  useEffect(() => { if (still) { setPlaying(false); setPhase(last); } }, [still, last]);
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => setPhase((p) => (p + 1) % phases.length), phase === last ? 5200 : phase === 0 ? 3400 : 2800);
    return () => clearTimeout(timer);
  }, [playing, phase, last, phases.length]);

  const bad = [line(at.internet, at.test), line(at.test, at.live), line(at.live, at.money)];
  const shown = phase - 1; // how many red parts are drawn
  const closed = phase === last;
  const cut = mid(at.test, at.live, wide ? 0.42 : 0.5);
  const angle = (Math.atan2(at.live[1] - at.test[1], at.live[0] - at.test[0]) * 180) / Math.PI;
  const travel = { duration: 1.6, ease: "easeInOut" as const };
  const size = wide ? 19 : 14;

  type Side = "above" | "below" | "left" | "right";
  const label = (place: Place, text: string, side: Side, tone = "#fff") => {
    const [dx, dy, anchor] = { above: [0, -28, "middle"], below: [0, 42, "middle"], left: [-22, 5, "end"], right: [22, 5, "start"] }[side] as [number, number, "start" | "middle" | "end"];
    return (
      <text x={at[place][0] + dx} y={at[place][1] + dy} textAnchor={anchor} fill={tone} fontSize={size} fontWeight={650}
        stroke="var(--color-ink)" strokeWidth={7} strokeLinejoin="round" paintOrder="stroke">{text}</text>
    );
  };
  const stop = (place: Place, hot: boolean) => (
    <circle cx={at[place][0]} cy={at[place][1]} r={12} strokeWidth={4} className="transition-colors duration-300"
      fill={hot ? "var(--color-stop-bright)" : "var(--color-ink)"} stroke={hot ? "var(--color-stop-bright)" : "#fff"} />
  );

  return (
    <figure className="on-ink m-0">
      <svg viewBox={wide ? "0 0 1200 400" : "0 0 340 560"} className="mx-auto block w-full max-w-[440px] min-[900px]:max-w-none" role="img"
        aria-label={`Route picture. ${phases.map((p) => `${p.name}: ${p.text}`).join(" ")}`}>
        {/* the approved route, always open */}
        <path d={line(at.internet, at.gateway, at.live, at.money)} fill="none" stroke="var(--color-go-bright)" strokeWidth={4} />
        <path d={line(at.internet, at.test)} fill="none" stroke="var(--color-mist)" strokeWidth={4} opacity={0.55} />
        <motion.path d={line(at.test, at.sandbox)} fill="none" stroke="var(--color-mist)" strokeWidth={4} strokeDasharray="3 11"
          strokeLinecap="round" animate={{ opacity: phase === 0 || closed ? 0.8 : 0.15 }} transition={{ duration: 0.4 }} />
        {checks.map((g, i) => {
          const [x, y] = mid(at.gateway, at.live, 0.26 + i * 0.24);
          return (
            <g key={g}>
              <path d={wide ? `M${x} ${y - 15}V${y + 15}` : `M${x - 13} ${y}H${x + 13}`} stroke="var(--color-go-bright)" strokeWidth={6} />
              <text x={wide ? x : x - 21} y={wide ? y - 25 : y + 4.5} textAnchor={wide ? "middle" : "end"} fontSize={wide ? 16 : 12.5} fill="var(--color-go-bright)">
                {wide ? GUARDS[g] : GUARDS[g]!.replace("Amount l", "L")}
              </text>
            </g>
          );
        })}
        {/* the unsafe route, one part at a time */}
        {bad.map((d, i) => (
          <motion.path key={`${wide}${i}`} d={d} fill="none" stroke="var(--color-stop-bright)" strokeWidth={8} initial={false}
            animate={{ pathLength: shown > i ? 1 : 0, opacity: shown > i ? (closed ? (i === 0 ? 0.35 : 0) : 1) : 0 }}
            transition={{ pathLength: { duration: still ? 0 : 0.9, ease: "easeInOut" }, opacity: { duration: 0.25 } }} />
        ))}
        {closed && <path d={line(at.test, cut)} stroke="var(--color-stop-bright)" strokeWidth={8} opacity={0.35} />}
        {stop("internet", false)}{stop("gateway", false)}
        {stop("test", shown > 0 && !closed)}{stop("sandbox", false)}
        {stop("live", shown > 1 && !closed)}{stop("money", shown > 2 && !closed)}
        {label("internet", names[0]!, "above")}
        {label("gateway", stations(approved)[1]!, wide ? "above" : "left")}
        {label("test", entry!, wide ? "below" : "right")}
        {label("sandbox", "payout-sandbox", "below", "var(--color-mist)")}
        {label("live", target!, wide ? "above" : "right")}
        {label("money", end!, wide ? "above" : "right")}
        {/* coins */}
        {!still && playing && phase === 0 && [0, 0.5, 1].map((delay) => (
          <motion.circle key={delay} r={9} fill="var(--color-gold)" initial={{ cx: at.internet[0], cy: at.internet[1] }}
            animate={{ cx: [at.internet[0], at.gateway[0], at.live[0], at.money[0]], cy: [at.internet[1], at.gateway[1], at.live[1], at.money[1]] }}
            transition={{ ...travel, duration: 2.1, delay }} />
        ))}
        {!still && playing && phase === 4 && [0, 0.3, 0.6, 0.9].map((delay) => (
          <motion.circle key={delay} r={9} fill="var(--color-gold)" initial={{ cx: at.internet[0], cy: at.internet[1] }}
            animate={{ cx: [at.internet[0], at.test[0], at.live[0], at.money[0]], cy: [at.internet[1], at.test[1], at.live[1], at.money[1]] }}
            transition={{ ...travel, delay: 0.4 + delay }} />
        ))}
        {closed && (
          <motion.g initial={still ? false : { scale: 2.4 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 420, damping: 24 }}
            style={{ transformOrigin: `${cut[0]}px ${cut[1]}px`, transformBox: "view-box" }}>
            <g transform={`translate(${cut.join(" ")}) rotate(${angle})`}>
              <rect x={-6} y={-34} width={12} height={68} fill="var(--color-gold)" />
            </g>
            <text x={cut[0] + (wide ? 34 : 0)} y={cut[1] + (wide ? 26 : 56)} fontSize={wide ? 19 : 14} fontWeight={700} fill="var(--color-gold)"
              textAnchor={wide ? "start" : "middle"}>Route closed</text>
          </motion.g>
        )}
      </svg>
      <figcaption className="mt-6 grid gap-5 border-t border-ink-line pt-5 md:grid-cols-[1fr_auto] md:items-start">
        <div className="min-h-[7.5rem] md:min-h-[5.5rem]">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={phase} initial={still ? false : { y: 10 }} animate={{ y: 0 }} transition={{ duration: 0.25 }}>
              <p className={`heading text-xl ${closed ? "text-gold" : phase > 1 ? "text-stop-bright" : "text-white"}`}>{phases[phase]!.name}</p>
              <p className={`mt-1 max-w-[70ch] text-mist ${phase === 1 ? "code" : ""}`}>{phases[phase]!.text}</p>
            </motion.div>
          </AnimatePresence>
        </div>
        <div className="flex items-center gap-1">
          {phases.map((p, i) => (
            <button key={p.name} type="button" aria-label={`Show: ${p.name}`} aria-current={i === phase ? "step" : undefined}
              onClick={() => { setPlaying(false); setPhase(i); }} className="group grid h-11 w-8 place-items-center">
              <span className={`block h-1 w-full transition-colors ${i === phase ? "bg-gold" : "bg-ink-line group-hover:bg-mist"}`} />
            </button>
          ))}
          <button type="button" onClick={() => setPlaying((v) => !v)} className="ml-2 min-h-11 px-3 font-semibold text-white hover:text-gold">
            {playing ? "Pause" : "Play"}
          </button>
        </div>
      </figcaption>
    </figure>
  );
}
