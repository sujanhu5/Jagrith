import { useEffect, useState } from "react";
import { call } from "../lib/api";
import type { Loc, Snippet } from "../lib/types";

/** The lines around one place in the checked project, with that line marked. */
export function CodeView({ check, at }: { check: string; at: Loc }) {
  const [code, setCode] = useState<Snippet | null>(null);
  const [failed, setFailed] = useState("");
  useEffect(() => {
    let current = true;
    setFailed("");
    call<Snippet>(`/check/${check}/code?file=${encodeURIComponent(at.file)}&line=${at.line}`).then(
      (c) => current && setCode(c), (e: Error) => current && (setCode(null), setFailed(e.message)));
    return () => { current = false; };
  }, [check, at.file, at.line]);
  return (
    <figure>
      <figcaption className="code rounded-t-2xl bg-ink-2 px-5 py-3 text-white">{at.file}, line {at.line}</figcaption>
      {failed && <p className="rounded-b-2xl bg-ink p-4 text-mist">{failed}</p>}
      {code && (
        <pre className="code overflow-x-auto rounded-b-2xl bg-ink py-3 leading-relaxed text-mist" tabIndex={0} aria-label={`Code in ${at.file}`}>
          {code.lines.map((text, i) => {
            const number = code.first + i, here = number === code.line;
            return (
              <span key={number} className={`block w-max min-w-full pr-4 ${here ? "bg-stop text-white" : ""}`}>
                <span aria-hidden="true" className={`mr-4 inline-block w-14 text-right select-none ${here ? "text-white" : "text-[#8fa79f]"}`}>{number}</span>{text || " "}
              </span>
            );
          })}
        </pre>
      )}
    </figure>
  );
}
