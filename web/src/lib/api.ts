import { useCallback, useEffect, useState } from "react";

const DOWN = "The MoneyPath API is not answering. Start it with: moneypath-api";

export async function call<T>(path: string, body?: unknown, headers: Record<string, string> = {}): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error(DOWN);
  }
  let data: unknown;
  try {
    data = await reply.json();
  } catch {
    throw new Error(DOWN);
  }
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
