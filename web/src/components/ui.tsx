import { motion, useReducedMotion } from "framer-motion";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Loaded } from "../lib/api";
import type { Status } from "../lib/types";
import { Rise } from "./motion";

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
  gold: "bg-violet text-ink hover:bg-mint",
  ink: "bg-ink text-white hover:bg-violet-deep",
  line: "border border-ink/70 bg-white/50 text-ink hover:bg-ink hover:text-white",
  lineOnInk: "border border-white/40 bg-white/5 text-white hover:border-mint hover:text-mint",
};
export const buttonLook = (look: keyof typeof LOOKS) =>
  `inline-flex min-h-11 items-center justify-center gap-2 rounded-full px-6 py-2.5 font-semibold transition-colors duration-200 disabled:opacity-55 ${LOOKS[look]}`;

export function Button({ look = "ink", className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof LOOKS }) {
  return <button type="button" className={`${buttonLook(look)} ${className}`} {...rest} />;
}

/** about: the page that explains this tool. */
export function PageHead({ title, children, about }: { title: string; children: ReactNode; about?: string }) {
  return (
    <header className="wrap pt-14 pb-10 text-center md:pt-20 md:pb-14">
      <h1 tabIndex={-1} className="display mx-auto max-w-[19ch] text-[clamp(2.4rem,6vw,4.75rem)] outline-none"><Rise>{title}</Rise></h1>
      <div className="mx-auto mt-6 max-w-[60ch] text-lg text-quiet">{children}</div>
      {about && <Link to={`/features/${about}`} className="mt-5 inline-flex min-h-9 items-center font-semibold text-violet-deep underline underline-offset-4">What this does, step by step</Link>}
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
    <div role="alert" className={`my-4 rounded-2xl border p-4 ${onInk ? "border-stop-bright bg-ink-2 text-white" : "border-stop/40 bg-stop-soft"}`}>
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
    <div className={`flex flex-wrap items-baseline gap-x-5 gap-y-1 rounded-2xl px-6 py-4 ${look}`}>
      <strong className="heading text-2xl">{status}</strong>
      <span>{text}</span>
      {note && <span className="nums ml-auto text-sm">{note}</span>}
    </div>
  );
}

export function Patch({ text }: { text: string }) {
  return (
    <pre className="code overflow-x-auto rounded-2xl bg-ink p-4 leading-relaxed text-mist" tabIndex={0} aria-label="Change to the file">
      {text.trimEnd().split("\n").map((line, i) => (
        <span key={i} className={`block whitespace-pre-wrap ${/^\+(?!\+)/.test(line) ? "text-go-bright" : /^-(?!-)/.test(line) ? "text-stop-bright" : ""}`}>
          {line || " "}
        </span>
      ))}
    </pre>
  );
}
