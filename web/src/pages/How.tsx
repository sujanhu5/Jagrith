import { Link } from "react-router-dom";
import { buttonLook, PageHead, Reveal } from "../components/ui";

const PARTS = [
  { name: "Your files", text: "Kubernetes, Docker Compose, Terraform, FastAPI, Flask or AI tool code", tone: "border-ink" },
  { name: "Readers", text: "Turn each file into facts, and remember the file and line", tone: "border-ink" },
  { name: "Guard check", text: "Confirms in the code that a check can really refuse", tone: "border-ink" },
  { name: "Map", text: "Internet, services, keys, endpoints and payouts, joined by who can reach what", tone: "border-ink" },
  { name: "Search", text: "Follows every route and remembers which checks it has passed", tone: "border-gold" },
  { name: "Answer", text: "SAFE, UNSAFE or UNKNOWN, with the route, the line and a tested fix", tone: "border-ink" },
];
const IDEAS: [string, string][] = [
  ["Names prove nothing", "moneypath.yaml says which functions claim to be checks. MoneyPath then reads each one. It must be able to refuse, for the right reason, on every way through. An empty function called require_approval counts as no approval."],
  ["Remember the checks, not just the place", "Two routes can meet at the same service. One passed approval and one did not. If the search only remembered places, the good route would hide the bad one. So it remembers place and checks together."],
  ["Approved for what, exactly?", "A check can run, refuse properly, and still be useless, because it asked about another payout. MoneyPath follows the recipient and the amount from the request to the check and to the payment. If they differ, the approval does not count."],
  ["Not sure means no", "If a setting is decided on another machine, or a check lives in code MoneyPath cannot read, the answer is UNKNOWN. UNKNOWN fails the check, just like UNSAFE."],
  ["A change cannot rewrite its own rules", "When two versions are compared, the stricter amount limit wins, and a payout that was listed before still counts."],
  ["No AI in the decision", "The same files always give the same answer. The explanations are fixed templates. You can plug in an AI to reword them, but it gets a copy and cannot change the result."],
];

const WORDS: [string, string][] = [
  ["Payout", "The line of code that really sends money: a refund, a withdrawal, a transfer."],
  ["Route", "Every step from the internet to a payout. Address, service, function, money."],
  ["Address", "A place on the web that your app answers, such as POST /refund."],
  ["Check", "Code that can say no before money leaves. MoneyPath wants three: a login, an amount limit and an approval."],
  ["Login", "Proof of who is asking. It does not say whether they may do this."],
  ["Amount limit", "The most that one payment may be. It keeps a mistake small."],
  ["Approval", "A yes from a person or a written rule, for one exact payment."],
  ["AI tool", "A function that an AI agent may call by itself. If it pays, it is a door to your money."],
  ["Pull request", "A proposed change on GitHub that others look at before it counts."],
];

export function How() {
  return (
    <>
      <PageHead title="A map, a search and a healthy lack of trust.">
        <p>MoneyPath treats a project like a train map. The internet is the first station and a payout is the last. Then it asks if any line gets there without three stamps on the ticket: login, amount limit and approval.</p>
      </PageHead>
      <section className="wrap py-16 md:py-24">
        <h2 className="heading text-3xl">From files to an answer</h2>
        <ol className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {PARTS.map((p, i) => (
            <li key={p.name} className="glass p-6">
              <span className={`nums grid size-10 place-items-center rounded-full font-semibold ${p.tone === "border-gold" ? "bg-violet" : "bg-ink text-white"}`}>{i + 1}</span>
              <h3 className="heading mt-5 text-xl">{p.name}</h3><p className="mt-1 text-quiet">{p.text}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="wrap">
        <div className="glass px-6 py-4 md:px-12 md:py-8">
          {IDEAS.map(([name, text]) => (
            <Reveal key={name} className="grid gap-3 border-t border-line py-8 first:border-0 md:grid-cols-[1fr_1.4fr] md:gap-12 md:py-10">
              <h2 className="heading max-w-[18ch] text-3xl">{name}</h2><p className="max-w-[60ch] text-lg">{text}</p>
            </Reveal>
          ))}
        </div>
      </section>
      <section id="words" className="wrap scroll-mt-28 pt-20 md:pt-28">
        <h2 className="heading text-3xl">Words explained</h2>
        <p className="mt-3 max-w-[56ch] text-lg text-quiet">The words you meet on this site, without the jargon.</p>
        <dl className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{WORDS.map(([w, text]) => <div key={w} className="glass p-6"><dt className="heading text-xl">{w}</dt><dd className="mt-2">{text}</dd></div>)}</dl>
      </section>
      <section className="wrap grid gap-12 py-16 md:grid-cols-2 md:py-28">
        <div>
          <h2 className="heading text-3xl">What it can catch</h2>
          <ul className="mt-5">{["A test system pointed at live payouts", "A check switched off by a setting", "A check that runs too late, or not on every path", "A key shared with the wrong service", "An approval for one payout used to send another", "Two safe changes that open a route together", "A limit raised above the policy"].map((t) => <li key={t} className="border-t border-line py-3">{t}</li>)}</ul>
        </div>
        <div>
          <h2 className="heading text-3xl">What it cannot catch</h2>
          <ul className="mt-5">{["A stolen login on an approved route. That is the payout brake's job", "Payout code that moneypath.yaml does not name", "Settings changed by hand on a live machine", "Apps that are not built with FastAPI, Flask or Python AI tools. They give UNKNOWN"].map((t) => <li key={t} className="border-t border-line py-3">{t}</li>)}</ul>
        </div>
        <Link to="/live-demo" className={`${buttonLook("ink")} justify-self-start`}>Try it in the live demo</Link>
      </section>
    </>
  );
}
