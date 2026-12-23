import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { call } from "../lib/api";
import { pullsOf, repoOf, TooMany, type Pull } from "../lib/github";
import { ago, useNow } from "../lib/time";
import type { PullReview } from "../lib/types";
import { Review } from "./PullRequest";
import { Button, Problem } from "./ui";

const EVERY = 90_000; // GitHub allows 60 questions an hour, and each check needs two
type Check = { sha: string; busy?: true; error?: string; review?: PullReview };
const saved = () => { try { return localStorage.getItem("jagrith-watch") ?? ""; } catch { return ""; } };
const save = (repo: string) => { try { if (repo) localStorage.setItem("jagrith-watch", repo); else localStorage.removeItem("jagrith-watch"); } catch { /* private window */ } };
const LOOK = { blocked: ["Blocked", "bg-stop text-white"], passed: ["Passed", "bg-go text-white"], not_checked: ["Not checked", "bg-gold text-ink"] } as const;
const kind = (p: Pull) => p.merged_at ? "Merged" : p.state === "closed" ? "Closed" : p.draft ? "Draft" : "Open";

/** The pull requests of a real project, as they are at GitHub right now. New ones are checked by themselves. */
export function LivePulls() {
  const [text, setText] = useState(saved);
  const [repo, setRepo] = useState("");
  const [pulls, setPulls] = useState<Pull[] | null>(null);
  const [checks, setChecks] = useState<Record<number, Check>>({});
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [asked, setAsked] = useState(0);
  const now = useNow(5000);
  const known = useRef<Map<number, string> | null>(null), current = useRef(""), rest = useRef(0), line = useRef<Promise<void>>(Promise.resolve());

  const check = useCallback((p: Pull, name: string) => {
    const mine = () => current.current === name, set = (c: Check) => mine() && setChecks((all) => ({ ...all, [p.number]: c }));
    set({ sha: p.head.sha, busy: true });
    line.current = line.current.then(async () => { // one after another
      if (!mine()) return;
      try { set({ sha: p.head.sha, review: await call<PullReview>("/review/github", { link: `https://github.com/${name}/pull/${p.number}` }) }); }
      catch (e) { set({ sha: p.head.sha, error: (e as Error).message }); }
    });
  }, []);

  const look = useCallback(async (name: string) => {
    if (Date.now() < rest.current) return;
    try {
      const next = await pullsOf(name);
      if (current.current !== name) return;
      setPulls(next); setAsked(Date.now()); setError("");
      const before = known.current;
      known.current = new Map(next.map((p) => [p.number, p.head.sha]));
      const fresh = before ? next.filter((p) => p.state === "open" && before.get(p.number) !== p.head.sha) : [];
      fresh.forEach((p) => check(p, name));
      if (fresh[0]) setOpen(fresh[0].number);
    } catch (e) {
      if (current.current !== name) return;
      if (e instanceof TooMany) rest.current = e.until;
      setError((e as Error).message);
    }
  }, [check]);

  useEffect(() => {
    current.current = repo;
    if (!repo) return;
    void look(repo);
    const timer = setInterval(() => { if (!document.hidden) void look(repo); }, EVERY);
    const back = () => { if (!document.hidden) void look(repo); };
    document.addEventListener("visibilitychange", back);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", back); current.current = ""; };
  }, [repo, look]);

  const start = (e: FormEvent) => {
    e.preventDefault();
    const name = repoOf(text);
    if (!name) return setError("Give the link of a public project, such as https://github.com/owner/project");
    known.current = null; rest.current = 0; setPulls(null); setChecks({}); setOpen(null); setError(""); setAsked(0); save(name); setRepo(name);
  };
  const stop = () => { setRepo(""); setPulls(null); setError(""); save(""); setText(""); };
  const shown = open === null ? undefined : checks[open];

  return (
    <section aria-labelledby="live-pulls">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div><h2 id="live-pulls" className="display text-[clamp(1.9rem,4vw,3rem)]">Watch a real project</h2>
          <p className="mt-3 max-w-[62ch] text-lg text-quiet">These are the pull requests at GitHub right now. Leave the page open: a new one appears here by itself, and is checked at once.</p></div>
        {repo && <p role="status" className="flex items-center gap-2 font-semibold"><span aria-hidden="true" className={`size-2.5 rounded-full ${error ? "bg-gold" : "animate-pulse bg-go"}`} />{error ? "Waiting" : asked ? `Live, looked ${ago(asked, now)}` : "Asking GitHub…"}</p>}
      </div>
      <form onSubmit={start} className="glass mt-6 flex flex-wrap items-end gap-3 p-5">
        <label className="min-w-0 flex-1 basis-72 font-semibold" htmlFor="watch">Public GitHub project
          <input id="watch" value={text} onChange={(e) => setText(e.target.value)} placeholder="https://github.com/owner/project" spellCheck={false} className="mt-1 block min-h-11 w-full rounded-xl border border-quiet/60 bg-white px-4 font-normal" /></label>
        <Button type="submit" disabled={!text.trim()}>{repo ? "Watch this one" : "Start watching"}</Button>
        {repo && <Button look="line" onClick={stop}>Stop</Button>}
      </form>
      {error && <Problem message={error} />}
      {pulls && <div className="mt-6 grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-[26rem_minmax(0,1fr)]">
        <div>
          {pulls.length === 0 && <p className="callout">{repo} has no pull request yet. Open one, and it appears here within two minutes.</p>}
          <ul className="grid gap-3">
            <AnimatePresence initial={false}>
              {pulls.map((p) => {
                const c = checks[p.number], verdict = c?.review && LOOK[c.review.verdict];
                return (
                  <motion.li key={p.number} layout initial={{ x: 28 }} animate={{ x: 0 }} transition={{ duration: 0.35 }} className={`glass p-4 ${open === p.number ? "ring-2 ring-violet-deep" : ""}`}>
                    <p className="font-semibold [overflow-wrap:anywhere]">{p.title}</p>
                    <p className="mt-1 text-[0.95rem] text-quiet"><a href={p.html_url} target="_blank" rel="noreferrer" className="underline underline-offset-4">#{p.number}</a>, {kind(p)}, changed {ago(Date.parse(p.updated_at), now)}</p>
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      {verdict && <span className={`rounded-full px-3 py-1 text-[0.95rem] font-semibold ${verdict[1]}`}>{verdict[0]}</span>}
                      {c?.busy ? <span role="status" className="text-quiet">Reading both versions…</span>
                        : c ? <Button look="line" onClick={() => setOpen(p.number)} aria-label={`Show the result for number ${p.number}`}>Show result</Button>
                          : <Button look="line" onClick={() => { setOpen(p.number); check(p, repo); }} aria-label={`Check number ${p.number}`}>Check it</Button>}
                    </div>
                  </motion.li>);
              })}
            </AnimatePresence>
          </ul>
        </div>
        <div className="min-w-0" aria-live="polite">
          {shown?.busy && <p className="heading py-6 text-xl">Downloading both versions and comparing…</p>}
          {shown?.error && <Problem message={shown.error} />}
          {shown?.review && <Review r={shown.review} />}
          {!shown && pulls.length > 0 && <p className="border-t border-line pt-4 text-lg text-quiet">Choose a pull request. Its code is only read, and never run.</p>}
        </div>
      </div>}
    </section>
  );
}
