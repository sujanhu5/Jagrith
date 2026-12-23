import { useCallback, useEffect, useRef, useState } from "react";

export interface LivePayout { id: number; recipient: string; amount_paise: number; status: "allowed" | "paused" | "approved" | "rejected"; reasons: { rule: string; text: string }[]; needs: number; source: string; created_ms: number; done_ms: number | null; answers: { name: string; yes: boolean; at_ms: number }[]; yours: boolean }
export interface LiveRules { large_amount_paise: number; new_recipient_paise: number; speed_count: number; total_paise: number }
export interface LiveState { now_ms: number; rules: LiveRules; ruled_by: string; people: { name: string; you: boolean }[]; payouts: LivePayout[] }
/** token: lets people answer. key: lets an app ask, and only whoever opened the room has it. */
export interface Pass { room: string; token: string; key?: string; name: string }

const PASS = "jagrith-room", DEVICE = "jagrith-device";
const read = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k: string, v: string | null) => { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* private window */ } };
export const newKey = () => crypto.randomUUID();
let device = "";
/** A number that this browser made up. It keeps one person from saying yes twice by accident, and proves nothing. */
const thisDevice = () => { device ||= read(DEVICE) ?? newKey(); write(DEVICE, device); return device; };

export function savedPass(): Pass | null {
  try { const p = JSON.parse(read(PASS) ?? "null") as Pass | null; return p && /^[0-9a-f]{24}$/.test(p.room) && p.token ? p : null; } catch { return null; }
}
export const savePass = (p: Pass | null) => write(PASS, p && JSON.stringify(p));

/** The secret stands behind the #, which browsers never send to a server. */
export const inviteLink = (p: Pass) => `${location.origin}/payout-brake#room=${p.room}.${p.token}`;
export function invited(hash: string): { room: string; token: string } | null {
  const m = /^#room=([0-9a-f]{24})\.([0-9a-f]{48})$/.exec(hash);
  return m ? { room: m[1]!, token: m[2]! } : null;
}

export async function openRoom(name: string): Promise<Pass> {
  const reply = await fetch("/api/live", { method: "POST", headers: { "X-MoneyPath": "1", "Content-Type": "application/json" }, body: "{}" }).catch(() => null);
  const data = await reply?.json().catch(() => null) as (Pass & { detail?: string }) | null;
  if (!reply?.ok || !data?.room) throw new Error(data?.detail ?? "The room could not be opened. Check your connection and try again.");
  return { room: data.room, token: data.token, key: data.key, name };
}

type Line = "joining" | "live" | "lost" | "closed";
export function useRoom(pass: Pass) {
  const [state, setState] = useState<LiveState | null>(null);
  const [line, setLine] = useState<Line>("joining");
  const [why, setWhy] = useState("");
  const [problem, setProblem] = useState("");
  const [ahead, setAhead] = useState(0); // how much this clock is ahead of the room's
  const socket = useRef<WebSocket | null>(null);
  const { room, token, name } = pass;
  useEffect(() => {
    let stop = false, tries = 0, timer: ReturnType<typeof setTimeout>, beat: ReturnType<typeof setInterval>;
    const connect = () => {
      const s = socket.current = new WebSocket(`${location.origin.replace(/^http/, "ws")}/api/live/${room}/socket`);
      s.onopen = () => { s.send(JSON.stringify({ do: "join", token, device: thisDevice(), name })); beat = setInterval(() => s.readyState === 1 && s.send('{"do":"ping"}'), 30_000); };
      s.onmessage = (e: MessageEvent<string>) => {
        const said = JSON.parse(e.data) as Partial<LiveState> & { problem?: string; pong?: true };
        if (said.pong) return;
        if (said.problem) return setProblem(said.problem);
        if (said.payouts) { tries = 0; setLine("live"); setAhead(Date.now() - said.now_ms!); setState(said as LiveState); }
      };
      s.onclose = (e) => {
        clearInterval(beat);
        if (stop) return;
        if (e.code === 4001 || e.code === 4004 || e.code === 4000) { setLine("closed"); setWhy(e.reason); return; }
        setLine("lost");
        const again = () => { if (!stop) timer = setTimeout(connect, Math.min(15_000, 700 * 2 ** tries++)); };
        // A browser does not say why a socket could not be opened, so ask if the room still exists.
        if (tries > 1) fetch(`/api/live/${room}/payouts/1`).then((r) => { if (r.status === 404 && !stop) { setLine("closed"); setWhy("This room is gone. A room is deleted when nobody uses it for three days."); } else again(); }, again);
        else again();
      };
    };
    setLine("joining"); connect();
    const wake = () => { if (!document.hidden && socket.current?.readyState === 3 && !stop) { clearTimeout(timer); tries = 0; connect(); } };
    document.addEventListener("visibilitychange", wake); window.addEventListener("online", wake);
    return () => { stop = true; clearTimeout(timer); clearInterval(beat); socket.current?.close(); document.removeEventListener("visibilitychange", wake); window.removeEventListener("online", wake); };
  }, [room, token, name]);
  const say = useCallback((message: object) => {
    setProblem("");
    if (socket.current?.readyState === 1) socket.current.send(JSON.stringify(message)); else setProblem("There is no connection right now. Nothing was sent.");
  }, []);
  return { state, line, why, problem, ahead, say };
}
