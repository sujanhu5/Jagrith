import { motion, useReducedMotion } from "framer-motion";
import { Component, lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { Footer, Header } from "./components/Header";
import { Problem } from "./components/ui";
import { HOSTED, watch } from "./hosted/server";
import { Agents } from "./pages/Agents";
import { Approvals } from "./pages/Approvals";
import { Brake } from "./pages/Brake";
import { CheckCode } from "./pages/CheckCode";
import { FeaturePage } from "./pages/FeaturePage";
import { Features } from "./pages/Features";
import { Home } from "./pages/Home";
import { How } from "./pages/How";
import { Outside } from "./pages/Outside";
import { Permits } from "./pages/Permits";
import { Results } from "./pages/Results";

const LiveDemo = lazy(() => import("./pages/LiveDemo"));
/** Reached from the Approvals page, not from the menu. */
const MORE = [{ to: "/features", name: "All options" }, { to: "/permits", name: "Permits" }, { to: "/payout-brake", name: "Payout brake" }];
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

/** The hosted site runs Python in the visitor's browser. That takes a few seconds the first time. */
function Starting() {
  const [state, setState] = useState("off");
  useEffect(() => watch(setState), []);
  return state === "starting" ? <p role="status" className="fixed right-4 bottom-4 z-50 max-w-[24rem] glass px-5 py-3 text-ink">Starting Jagrith in your browser. The first time takes a few seconds.</p> : null;
}

export function App() {
  const { pathname, hash } = useLocation();
  const still = useReducedMotion();
  const main = useRef<HTMLElement>(null);
  const first = useRef(true);
  useEffect(() => {
    const page = [...PAGES, ...MORE].find((p) => p.to === pathname);
    if (!pathname.startsWith("/features/")) document.title = page ? `${page.name} | Jagrith` : "Jagrith";
    if (first.current) { first.current = false; return; }
    window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [pathname]);
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [pathname, hash]);
  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip">
      <a href="#main" className="absolute -top-20 left-4 z-50 rounded-full bg-violet px-4 py-3 font-semibold text-ink focus:top-2">Skip to content</a>
      <Header />
      {!still && (
        <motion.div key={`line${pathname}`} aria-hidden="true" className="pointer-events-none fixed inset-x-0 top-0 z-50 h-1 origin-left bg-linear-to-r from-violet to-mint"
          initial={{ scaleX: 0 }} animate={{ scaleX: [0, 1, 1], opacity: [1, 1, 0] }} transition={{ duration: 0.9, times: [0, 0.65, 1] }} />
      )}
      <main id="main" ref={main} tabIndex={-1} className="flex-1 outline-none">
        <motion.div key={pathname} initial={still ? false : { y: 18 }} animate={{ y: 0 }} transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}>
          <Catch key={pathname}>
            <Suspense fallback={<p role="status" className="wrap py-20">Loading page…</p>}>
              <Routes>
                <Route path="/" element={<Home />} />
                <Route path="/features" element={<Features />} />
                <Route path="/features/:id" element={<FeaturePage />} />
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
      <Footer hosted={HOSTED} />
    </div>
  );
}
