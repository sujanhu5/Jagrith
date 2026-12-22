import { motion, useReducedMotion } from "framer-motion";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Loaded } from "../lib/api";
import type { Status } from "../lib/types";

/** Slides content into place. It never starts invisible, so nothing is lost if the animation does not run. */
export function Reveal({ children, className, delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  const still = useReducedMotion();
  return (
    <motion.div className={className} initial={still ? false : { y: 36 }} whileInView={{ y: 0 }}
      viewport={{ once: true, margin: "0px 0px -8% 0px" }} transition={{ duration: 0.7, delay, ease: [0.16, 1, 0.3, 1] }}>
      {children}
    </motion.div>
  );
}

const LOOKS = {
  gold: "bg-gold text-ink hover:bg-white",
  ink: "bg-ink text-white hover:bg-go",
  line: "border border-current hover:bg-ink hover:text-white",
  lineOnInk: "border border-mist text-white hover:border-gold hover:text-gold",
};
export const buttonLook = (look: keyof typeof LOOKS) =>
  `inline-flex min-h-11 items-center justify-center gap-2 px-5 py-2.5 font-semibold transition-colors duration-200 disabled:opacity-55 ${LOOKS[look]}`;

export function Button({ look = "ink", className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof LOOKS }) {
  return <button type="button" className={`${buttonLook(look)} ${className}`} {...rest} />;
}

export function PageHead({ title, children }: { title: string; children: ReactNode }) {
  return (
    <header className="on-ink bg-ink text-white">
      <div className="wrap pt-14 pb-14 md:pt-24 md:pb-20">
        <h1 tabIndex={-1} className="display max-w-[18ch] text-[clamp(2.4rem,6.4vw,5.25rem)] outline-none">{title}</h1>
        <div className="mt-6 max-w-[58ch] text-lg text-mist">{children}</div>
      </div>
    </header>
  );
}

export function Load<T>({ loaded, reload, what, children, onInk = false }:
  { loaded: Loaded<T>; reload: () => void; what: string; children: (data: T) => ReactNode; onInk?: boolean }) {
  if (loaded.state === "ready") return <>{children(loaded.data)}</>;
  if (loaded.state === "loading") {
    return <p role="status" className={`py-10 ${onInk ? "text-mist" : "text-quiet"}`}>Loading {what}…</p>;
  }
  return <Problem message={`Could not load ${what}. ${loaded.message}`} onRetry={reload} onInk={onInk} />;
}

export function Problem({ message, onRetry, onInk = false }: { message: string; onRetry?: () => void; onInk?: boolean }) {
  return (
    <div role="alert" className={`my-4 border-l-4 p-4 ${onInk ? "border-stop-bright bg-ink-2 text-white" : "border-stop bg-sheet"}`}>
      <p>{message}</p>
      {onRetry && <Button look={onInk ? "lineOnInk" : "line"} className="mt-3" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

const VERDICT: Record<Status, { text: string; look: string }> = {
  SAFE: { text: "Every route to a payout has all three checks.", look: "bg-go text-white" },
  UNSAFE: { text: "Money can leave without the required checks.", look: "bg-stop text-white" },
  UNKNOWN: { text: "A route could not be confirmed, so the change is blocked.", look: "bg-gold text-ink" },
};
export function Verdict({ status, note }: { status: Status; note?: string }) {
  const { text, look } = VERDICT[status];
  return (
    <div className={`flex flex-wrap items-baseline gap-x-5 gap-y-1 px-5 py-4 ${look}`}>
      <strong className="heading text-2xl">{status}</strong>
      <span>{text}</span>
      {note && <span className="nums ml-auto text-sm">{note}</span>}
    </div>
  );
}

export function Patch({ text }: { text: string }) {
  return (
    <pre className="code overflow-x-auto bg-ink p-4 leading-relaxed text-mist" tabIndex={0} aria-label="Change to the file">
      {text.trimEnd().split("\n").map((line, i) => (
        <span key={i} className={`block whitespace-pre-wrap ${/^\+(?!\+)/.test(line) ? "text-go-bright" : /^-(?!-)/.test(line) ? "text-stop-bright" : ""}`}>
          {line || " "}
        </span>
      ))}
    </pre>
  );
}
