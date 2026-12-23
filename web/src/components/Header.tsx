import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { FEATURES } from "../lib/features";
import { buttonLook } from "./ui";

export const REPO = "https://github.com/sujanhu5/Jagrith";
interface Item { to: string; name: string; text: string }
export const MENUS: { name: string; items: Item[]; note: Item }[] = [
  { name: "Features", items: FEATURES.map((f) => ({ to: `/features/${f.id}`, name: f.name, text: f.short })),
    note: { to: "/features", name: "See all options", text: "Start with what you want to do, and find the part that does it." } },
  { name: "Try it", items: [
    { to: "/check", name: "Check a project", text: "A ZIP file or a public GitHub link" },
    { to: "/check?what=change", name: "Watch pull requests", text: "Live from GitHub, checked as they come" },
    { to: "/ai-agents", name: "Trick an AI agent", text: "Talk to Mitra, who can send refunds" },
    { to: "/live-demo", name: "Change a setting", text: "Watch money find a new way out" },
    { to: "/approvals", name: "Approve payments", text: "Decide on unusual ones yourself" },
    { to: "/permits", name: "Cheat a permit", text: "Change a signed payment and see" },
    { to: "/payout-brake", name: "Stop a payout, live", text: "Approve together, from any phone" },
  ], note: { to: "/ai-agents", name: "Start with Mitra", text: "The quickest way to see why this matters." } },
  { name: "Proof", items: [
    { to: "/results", name: "Results", text: "124 test cases, with every mistake listed" },
    { to: "/outside-code", name: "Outside code", text: "Twenty projects by other people, bad first tries included" },
  ], note: { to: "/outside-code", name: "The first try went badly", text: "It found 2 of 26 ways to the money. We publish that, and what we learned." } },
  { name: "Learn", items: [
    { to: "/how-it-works", name: "How it works", text: "From your files to a clear answer" },
    { to: "/how-it-works#words", name: "Words explained", text: "Route, guard, payout and more, in plain English" },
    { to: `${REPO}/blob/main/docs/TRY_IT.md`, name: "Try it on your project", text: "A 30 minute guide on GitHub" },
  ], note: { to: REPO, name: "Open source", text: "Read the code, or tell us what it got wrong." } },
];

/** A page of this site, or a page elsewhere. */
export function Go({ to, className, children, onClick }: { to: string; className?: string; children: React.ReactNode; onClick?: () => void }) {
  return to.startsWith("http") ? <a href={to} className={className} target="_blank" rel="noreferrer" onClick={onClick}>{children}</a>
    : <Link to={to} className={className} onClick={onClick}>{children}</Link>;
}

export function Mark() {
  return (
    <svg viewBox="0 0 36 36" className="size-9" aria-hidden="true">
      <defs><linearGradient id="mark" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#b996ff" /><stop offset="1" stopColor="#3fe3bd" /></linearGradient></defs>
      <rect width="36" height="36" rx="11" fill="url(#mark)" />
      <path d="M6 25h8l7-14h9" fill="none" stroke="#14191b" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" /><path d="M17.8 8v20" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" />
    </svg>
  );
}

const Arrow = ({ up }: { up: boolean }) => <svg viewBox="0 0 12 8" className={`w-2.5 transition-transform duration-200 ${up ? "rotate-180" : ""}`} aria-hidden="true"><path d="M1 1.5 6 6.5 11 1.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>;

export function Header() {
  const [open, setOpen] = useState("");
  const [menu, setMenu] = useState(false);
  const place = useLocation();
  const box = useRef<HTMLElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const close = () => { setOpen(""); setMenu(false); };
  useEffect(close, [place]);
  useEffect(() => {
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) close(); };
    document.addEventListener("pointerdown", away);
    return () => { document.removeEventListener("pointerdown", away); clearTimeout(timer.current); };
  }, []);
  // A mouse opens a menu by resting on it. A click, a finger or the keyboard opens and closes it.
  const rest = (name: string, wait: number) => (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" || !window.matchMedia("(min-width: 1024px)").matches) return;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setOpen(name), wait);
  };
  const here = (items: Item[]) => place.pathname !== "/" && items.some((i) => i.to.split(/[?#]/)[0] === place.pathname);
  return (
    <header ref={box} className="sticky top-0 z-40 px-3 pt-3 md:px-5" onPointerLeave={rest("", 220)}
      onKeyDown={(e) => { if (e.key === "Escape") { const back = box.current?.querySelector<HTMLElement>('[aria-expanded="true"]'); close(); back?.focus(); } }}
      onBlur={(e) => { if (e.relatedTarget && !box.current?.contains(e.relatedTarget as Node)) close(); }}>
      <div className="glass relative mx-auto flex max-w-[80rem] flex-wrap items-center gap-x-4 rounded-[1.6rem] px-4 py-2 lg:px-5">
        <Link to="/" className="heading flex min-h-11 items-center gap-2.5 text-xl"><Mark />Jagrith</Link>
        <button type="button" className="ml-auto min-h-11 rounded-full px-4 font-semibold hover:bg-white lg:hidden" aria-expanded={menu} aria-controls="menu" onClick={() => setMenu(!menu)}>{menu ? "Close" : "Menu"}</button>
        <nav id="menu" aria-label="Main" className={`${menu ? "block" : "hidden"} max-h-[calc(100dvh-6rem)] w-full overflow-y-auto pb-3 lg:ml-6 lg:block lg:w-auto lg:flex-1 lg:overflow-visible lg:pb-0`}>
          <ul className="flex flex-col lg:flex-row lg:gap-1">
            {MENUS.map(({ name, items, note }) => (
              <li key={name} onPointerEnter={rest(name, open ? 0 : 90)}>
                <button type="button" aria-expanded={open === name} aria-controls={`menu-${name}`} onClick={() => { clearTimeout(timer.current); setOpen(open === name ? "" : name); }}
                  className={`flex min-h-11 w-full items-center gap-2 rounded-full px-4 font-semibold transition-colors hover:bg-white/80 lg:w-auto ${open === name ? "bg-white" : here(items) ? "bg-white/60" : ""}`}>
                  {name}<span className="ml-auto lg:ml-0"><Arrow up={open === name} /></span>
                </button>
                <div id={`menu-${name}`} hidden={open !== name} className="menu lg:absolute lg:inset-x-0 lg:top-full lg:pt-2.5">
                  <div className="grid gap-1 rounded-3xl p-1 lg:grid-cols-[1fr_18rem] lg:gap-4 lg:border lg:border-white lg:bg-[#fbfaff] lg:p-4 lg:shadow-glass">
                    <ul className={`grid content-start gap-1 ${items.length > 7 ? "sm:grid-cols-2 lg:grid-cols-3" : items.length > 3 ? "sm:grid-cols-2" : ""}`}>{items.map((i) => (
                      <li key={i.name}><Go to={i.to} onClick={close} className="group block rounded-2xl px-4 py-3 transition-colors hover:bg-violet-soft">
                        <span className="block font-semibold">{i.name}</span><span className="block text-[0.95rem] text-quiet">{i.text}</span></Go></li>))}
                    </ul>
                    <Go to={note.to} onClick={close} className="stage on-ink hidden content-end gap-1 rounded-2xl! p-5 lg:grid"><span className="heading text-xl">{note.name}</span><span className="text-[0.95rem] text-mist">{note.text}</span></Go>
                  </div>
                </div>
              </li>))}
          </ul>
        </nav>
        <div className="hidden lg:ml-auto lg:block"><Link to="/check" className={buttonLook("ink")}>Check your code</Link></div>
      </div>
    </header>
  );
}

export function Footer({ hosted }: { hosted: boolean }) {
  return (
    <footer className="on-ink px-3 pt-24 pb-3 md:px-5 md:pb-5">
      <div className="stage mx-auto max-w-[84rem] p-7 md:p-12">
        <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-[1.3fr_1fr_1fr_1fr_1fr]">
          <div><p className="heading flex items-center gap-2.5 text-2xl"><Mark />Jagrith</p><p className="mt-4 max-w-[30ch] text-mist">Finds the ways money can leave your system without a yes.</p></div>
          {MENUS.map((m) => (
            <nav key={m.name} aria-label={`${m.name}, at the end of the page`}><h2 className="font-semibold">{m.name}</h2>
              <ul className="mt-2">{m.items.map((i) => <li key={i.name}><Go to={i.to} className="inline-flex min-h-9 items-center text-mist underline-offset-4 hover:text-mint hover:underline">{i.name}</Go></li>)}</ul></nav>))}
        </div>
        <div className="mt-10 grid gap-3 border-t border-white/15 pt-6 text-[0.95rem] text-mist md:grid-cols-2">
          <p className="max-w-[60ch]">{hosted ? "Jagrith runs inside your browser. Code that you check is not sent anywhere." : "Jagrith runs on your own computer."} PayNest, MiniPay, CloudPay and Banyan Goods are fictional, and no real money moves.</p>
          <p className="md:text-right">Independent work. Not connected to or endorsed by any payment company.</p>
        </div>
      </div>
    </footer>
  );
}
