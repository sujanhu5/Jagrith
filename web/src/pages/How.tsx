import { Link } from "react-router-dom";
import { buttonLook, PageHead, Reveal } from "../components/ui";

const PARTS = [
  { name: "Your files", text: "Kubernetes, Docker Compose, Terraform, FastAPI or Flask code and moneypath.yaml", tone: "border-ink" },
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

export function How() {
  return (
    <>
      <PageHead title="A map, a search and a healthy lack of trust.">
        <p>MoneyPath treats a project like a train map. The internet is the first station and a payout is the last. Then it asks if any line gets there without three stamps on the ticket: login, amount limit and approval.</p>
      </PageHead>
      <section className="wrap py-16 md:py-24">
        <h2 className="heading text-3xl">From files to an answer</h2>
        <ol className="mt-8 grid gap-0 md:grid-cols-3 lg:grid-cols-6">
          {PARTS.map((p, i) => (
            <li key={p.name} className="relative border-l-4 border-ink py-5 pl-6 md:border-t-4 md:border-l-0 md:pt-8 md:pr-5 md:pl-0">
              <span aria-hidden="true" className={`absolute top-6 -left-[12px] size-5 rounded-full border-4 bg-paper md:-top-[12px] md:left-0 ${p.tone}`} />
              <h3 className="font-bold">{i + 1}. {p.name}</h3><p className="mt-1 text-[0.98rem] text-quiet">{p.text}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="bg-sheet py-16 md:py-28">
        <div className="wrap">
          {IDEAS.map(([name, text]) => (
            <Reveal key={name} className="grid gap-3 border-t border-ink py-8 md:grid-cols-[1fr_1.4fr] md:gap-12 md:py-10">
              <h2 className="heading max-w-[18ch] text-3xl">{name}</h2><p className="max-w-[60ch] text-lg">{text}</p>
            </Reveal>
          ))}
        </div>
      </section>
      <section className="wrap grid gap-12 py-16 md:grid-cols-2 md:py-28">
        <div>
          <h2 className="heading text-3xl">What it can catch</h2>
          <ul className="mt-5">{["A test system pointed at live payouts", "A check switched off by a setting", "A check that runs too late, or not on every path", "A key shared with the wrong service", "An approval for one payout used to send another", "Two safe changes that open a route together", "A limit raised above the policy"].map((t) => <li key={t} className="border-t border-line py-3">{t}</li>)}</ul>
        </div>
        <div>
          <h2 className="heading text-3xl">What it cannot catch</h2>
          <ul className="mt-5">{["A stolen login on an approved route. That is the payout brake's job", "Payout code that moneypath.yaml does not name", "Settings changed by hand on a live machine", "Code that is not FastAPI. It gives UNKNOWN"].map((t) => <li key={t} className="border-t border-line py-3">{t}</li>)}</ul>
        </div>
        <Link to="/live-demo" className={`${buttonLook("ink")} justify-self-start`}>Try it in the live demo</Link>
      </section>
    </>
  );
}
