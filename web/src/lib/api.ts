import { useCallback, useEffect, useState } from "react";

import { HOSTED, send } from "../hosted/server";

const DOWN = HOSTED ? "This part of Jagrith could not start in your browser. Reload the page, or try a newer browser."
  : "The Jagrith API is not answering. Start it with: moneypath-api";

export const call = <T>(path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> =>
  ask<T>(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-MoneyPath": "1", ...headers }, body: JSON.stringify(body),
  });

export const sendFile = <T>(path: string, file: Blob): Promise<T> =>
  ask<T>(path, { method: "POST", headers: { "Content-Type": "application/zip", "X-MoneyPath": "1" }, body: file });

async function ask<T>(path: string, init: RequestInit): Promise<T> {
  let reply: Response;
  try {
    reply = await (HOSTED ? send(path, init) : fetch(`/api${path}`, init));
  } catch {
    throw new Error(DOWN);
  }
  let data: unknown;
  try {
    data = await reply.json();
  } catch {
    throw new Error(DOWN);
  }
  // Nothing here asks in a wrong way. The page is newer than the program that answers.
  if (reply.status === 405) throw new Error(HOSTED ? "Jagrith was updated just now. Reload this page to get the new version." : "This page is newer than the program behind it. Stop moneypath-api and start it again.");
  if (!reply.ok) {
    const detail = (data as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : "The API refused this request. Check the values and try again.");
  }
  return data as T;
}

export type Loaded<T> =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; data: T };

export function useApi<T>(path: string) {
  const [loaded, setLoaded] = useState<Loaded<T>>({ state: "loading" });
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    let current = true;
    setLoaded({ state: "loading" });
    call<T>(path).then(
      (data) => current && setLoaded({ state: "ready", data }),
      (error: Error) => current && setLoaded({ state: "error", message: error.message }),
    );
    return () => { current = false; };
  }, [path, turn]);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  const replace = useCallback((data: T) => setLoaded({ state: "ready", data }), []);
  return { loaded, reload, replace };
}
