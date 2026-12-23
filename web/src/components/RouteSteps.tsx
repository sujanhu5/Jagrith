import type { Route } from "../lib/types";

export function RouteSteps({ route }: { route: Route }) {
  return (
    <article className="glass p-5 md:p-7">
      <h3 className="heading text-2xl">{route.title}</h3>
      <p className="mt-2 max-w-[70ch] text-quiet">{route.summary}</p>
      <ol className="mt-5">
        {route.steps.map((step, i) => (
          <li key={step.node + i} className="grid grid-cols-[2rem_1fr] border-t border-line py-3 md:grid-cols-[2rem_1fr_auto] md:gap-4">
            <span className="nums font-semibold">{i + 1}</span>
            <span>{step.text}</span>
            {step.source && <span className="code col-start-2 text-quiet md:col-start-auto">{step.source.file}:{step.source.line}</span>}
          </li>
        ))}
      </ol>
      {route.responsible && (
        <p className="mt-2 border-t border-line pt-4">
          Look first at <strong className="code rounded-lg bg-gold px-2 py-1">{route.responsible.file}:{route.responsible.line}</strong>
        </p>
      )}
    </article>
  );
}
