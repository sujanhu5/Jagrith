import { motion, useReducedMotion } from "framer-motion";
import { Component, lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Problem } from "./components/ui";
import { HOSTED, watch } from "./hosted/server";
import { Agents } from "./pages/Agents";
import { Approvals } from "./pages/Approvals";
import { Brake } from "./pages/Brake";
import { CheckCode } from "./pages/CheckCode";
import { Home } from "./pages/Home";
import { How } from "./pages/How";
import { Outside } from "./pages/Outside";
import { Permits } from "./pages/Permits";
import { Results } from "./pages/Results";

const LiveDemo = lazy(() => import("./pages/LiveDemo"));
/** Reached from the Approvals page, not from the menu. */
const MORE = [{ to: "/permits", name: "Permits" }, { to: "/payout-brake", name: "Payout brake" }];
const PAGES = [
  { to: "/check", name: "Check my code" }, { to: "/approvals", name: "Approvals" }, { to: "/ai-agents", name: "AI agents" }, { to: "/live-demo", name: "Live demo" },
  { to: "/results", name: "Results" }, { to: "/outside-code", name: "Outside code" }, { to: "/how-it-works", name: "How it works" },
];

class Catch extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <div className="wrap py-20"><Problem message="This page stopped working." onRetry={() => window.location.reload()} /></div>
      : this.props.children;
  }
}

function Header() {
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  return (
    <header className="on-ink sticky top-0 z-40 border-b border-ink-line bg-ink text-white"
      onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      <div className="wrap flex min-h-16 flex-wrap items-center justify-between">
        <Link to="/" className="flex min-h-11 items-center gap-3 text-lg font-bold" style={{ fontStretch: "115%" }}>
          <svg viewBox="0 0 32 24" className="h-6" aria-hidden="true">
            <path d="M0 18h10l8-13h14" fill="none" stroke="var(--color-gold)" strokeWidth="4" /><path d="M14 0v24" stroke="#fff" strokeWidth="4" />
          </svg>
          MoneyPath
        </Link>
        <button type="button" className="min-h-11 px-2 font-semibold lg:hidden" aria-expanded={open} aria-controls="menu" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Menu"}
        </button>
        <nav id="menu" aria-label="Main" className={`${open ? "block" : "hidden"} w-full pb-4 lg:block lg:w-auto lg:pb-0`}>
          <ul className="flex flex-col lg:flex-row lg:gap-5 xl:gap-7">
            {PAGES.map((p) => (
              <li key={p.to} className="border-t border-ink-line lg:border-0">
                <NavLink to={p.to} className={({ isActive }) =>
                  `flex min-h-11 items-center border-b-2 transition-colors hover:text-gold ${isActive ? "border-gold text-gold" : "border-transparent"}`}>
                  {p.name}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </header>
  );
}

/** The hosted site runs Python in the visitor's browser. That takes a few seconds the first time. */
function Starting() {
  const [state, setState] = useState("off");
  useEffect(() => watch(setState), []);
  return state === "starting" ? <p role="status" className="fixed right-4 bottom-4 z-50 max-w-[24rem] border-2 border-ink bg-gold px-4 py-3 text-ink">Starting MoneyPath in your browser. The first time takes a few seconds.</p> : null;
}

export function App() {
  const { pathname } = useLocation();
  const still = useReducedMotion();
  const main = useRef<HTMLElement>(null);
  const first = useRef(true);
  useEffect(() => {
    const page = [...PAGES, ...MORE].find((p) => p.to === pathname);
    document.title = page ? `${page.name} | MoneyPath` : "MoneyPath";
    if (first.current) { first.current = false; return; }
    window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [pathname]);
  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip">
      <a href="#main" className="absolute -top-20 left-4 z-50 bg-gold px-4 py-3 font-semibold text-ink focus:top-2">Skip to content</a>
      <Header />
      {!still && (
        <motion.div key={`line${pathname}`} aria-hidden="true" className="pointer-events-none fixed inset-x-0 top-16 z-50 h-1 origin-left bg-gold"
          initial={{ scaleX: 0 }} animate={{ scaleX: [0, 1, 1], opacity: [1, 1, 0] }} transition={{ duration: 0.9, times: [0, 0.65, 1] }} />
      )}
      <main id="main" ref={main} tabIndex={-1} className="flex-1 outline-none">
        <motion.div key={pathname} initial={still ? false : { y: 18 }} animate={{ y: 0 }} transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}>
          <Catch key={pathname}>
            <Suspense fallback={<p role="status" className="wrap py-20">Loading page…</p>}>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/check" element={<CheckCode />} />
                <Route path="/approvals" element={<Approvals />} />
                <Route path="/ai-agents" element={<Agents />} />
                <Route path="/live-demo" element={<LiveDemo />} />
                <Route path="/permits" element={<Permits />} />
                <Route path="/payout-brake" element={<Brake />} />
                <Route path="/results" element={<Results />} />
                <Route path="/outside-code" element={<Outside />} />
                <Route path="/how-it-works" element={<How />} />
                <Route path="*" element={
                  <div className="wrap py-24"><h1 className="display text-5xl">This page does not exist</h1>
                    <Link to="/" className="mt-6 inline-block underline">Go to the home page</Link></div>} />
              </Routes>
            </Suspense>
          </Catch>
        </motion.div>
      </main>
      {HOSTED && <Starting />}
      <footer className="on-ink bg-ink text-mist">
        <div className="wrap grid gap-4 border-t border-ink-line py-10 md:grid-cols-2">
          <p className="max-w-[52ch]">{HOSTED ? "MoneyPath runs inside your browser. Code that you check is not sent anywhere." : "MoneyPath runs on your own computer."} PayNest, MiniPay, CloudPay and Banyan Goods are fictional, and no real money moves.</p>
          <p className="max-w-[52ch] md:justify-self-end">Independent work. Not connected to or endorsed by any payment company.</p>
        </div>
      </footer>
    </div>
  );
}
