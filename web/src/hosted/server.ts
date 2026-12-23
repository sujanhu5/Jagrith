/** The hosted site has no server. Requests go to Python in the background, or to an answer that was made ready with the site. */
import { askGithub, pullOf, type Pull } from "../lib/github";

export const HOSTED = import.meta.env.VITE_HOSTED === "1";
/** Answers that never change. They let the first page open before Python has loaded. */
export const READY = ["/results", "/outside", "/demo?system=compose", "/demo?system=cloud", "/permits",
  ...["risky", "lost-login", "raised-limit", "late-check", "someone-else", "harmless"].map((n) => `/review/example/${n}`)];
const fileOf = (path: string) => `/ready/${path.replace(/^\//, "").replace(/\W+/g, "-")}.json`;

type Waiting = { done: (r: Response) => void; fail: (e: Error) => void };
type State = "off" | "starting" | "ready" | "failed";
let thread: Worker | null = null, state: State = "off", number = 0;
const waiting = new Map<number, Waiting>(), listeners = new Set<(s: State) => void>();
const tell = (next: State) => { state = next; listeners.forEach((f) => f(next)); };
export const watch = (f: (s: State) => void) => { listeners.add(f); f(state); return () => { listeners.delete(f); }; };

function start(): Worker {
  if (thread) return thread;
  tell("starting");
  const next = thread = new Worker(new URL("./thread.ts", import.meta.url), { type: "module" });
  const lost = () => { tell("failed"); thread = null; waiting.forEach((w) => w.fail(new Error("Python stopped."))); waiting.clear(); next.terminate(); };
  next.onerror = lost;
  next.onmessage = ({ data }: MessageEvent<{ ready?: true; failed?: string; id: number; error?: string; status: number; headers: Record<string, string>; body: Uint8Array<ArrayBuffer> }>) => {
    if (data.ready) return tell("ready");
    if (data.failed) { console.error(data.failed); return lost(); }
    const w = waiting.get(data.id);
    waiting.delete(data.id);
    if (data.error) { console.error(data.error); w?.fail(new Error("Python could not answer.")); } else w?.done(new Response(data.body, { status: data.status, headers: data.headers }));
  };
  return next;
}

async function python(path: string, init: RequestInit): Promise<Response> {
  const headers = Object.fromEntries(new Headers(init.headers).entries());
  const body = init.body instanceof Blob ? new Uint8Array(await init.body.arrayBuffer()) : new TextEncoder().encode((init.body as string | undefined) ?? "");
  return new Promise((done, fail) => {
    const id = ++number, target = start();
    waiting.set(id, { done, fail });
    target.postMessage({ id, method: init.method ?? "GET", path: `/api${path}`, headers, body });
  });
}

/** A public GitHub project: the Cloudflare worker passes the ZIP on, because GitHub does not let other pages read it. */
async function github(init: RequestInit): Promise<Response> {
  const link = String((JSON.parse(init.body as string) as { link?: string }).link ?? "");
  const got = await fetch(`/api/github?link=${encodeURIComponent(link)}`, { headers: { "X-MoneyPath": "1" } });
  if (!got.ok) return got;
  const name = link.split("/").filter(Boolean).pop()?.replace(/\.git$/, "") ?? "project";
  return python(`/check/zip?name=${encodeURIComponent(name)}.zip`, { method: "POST", headers: { "Content-Type": "application/zip", "X-MoneyPath": "1" }, body: await got.blob() });
}

const REPOSITORY = "https://github.com/";
/** The two versions of a pull request. GitHub answers questions from this page itself. The ZIPs come through the Cloudflare worker. */
async function pull(init: RequestInit): Promise<Response> {
  const sorry = (detail: string, status = 422) => Response.json({ detail }, { status });
  const at = pullOf(String((JSON.parse(init.body as string) as { link?: string }).link ?? ""));
  if (!at) return sorry("Give the link of a pull request, such as https://github.com/owner/project/pull/12");
  try {
    const change = await askGithub<Pull>(`${at.repo}/pulls/${at.number}`);
    const from = await askGithub<{ merge_base_commit?: { sha?: string } }>(`${at.repo}/compare/${change.base.sha}...${change.head.sha}?per_page=1`);
    const zips = await Promise.all([from.merge_base_commit?.sha ?? change.base.sha, change.head.sha].map(async (sha) => {
      const got = await fetch(`/api/github?link=${encodeURIComponent(REPOSITORY + at.repo)}&at=${sha}`, { headers: { "X-MoneyPath": "1" } });
      if (!got.ok) throw new Error(((await got.json().catch(() => ({}))) as { detail?: string }).detail ?? "GitHub did not send the files.");
      return got.blob();
    }));
    const about = new URLSearchParams({ first: String(zips[0]!.size), name: `${at.repo}#${at.number}`, title: change.title.slice(0, 200) });
    return await python(`/review/zips?${about}`, { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-MoneyPath": "1" }, body: new Blob(zips) });
  } catch (e) { return sorry((e as Error).message, 502); }
}

export async function send(path: string, init: RequestInit): Promise<Response> {
  if (path.startsWith("/ai")) return fetch(`/api${path}`, init);
  if (path === "/check/github") return github(init);
  if (path === "/review/github") return pull(init);
  if (!init.method && READY.includes(path)) {
    const got = await fetch(fileOf(path));
    if (got.ok) return got;
  }
  return python(path, init);
}

/** Links such as "Download the tests" point at the API. Here the file is made in the browser. */
export function catchDownloads() {
  document.addEventListener("click", (e) => {
    const link = (e.target as Element | null)?.closest?.('a[href^="/api/"]');
    if (!link) return;
    e.preventDefault();
    void python(link.getAttribute("href")!.slice(4), {}).then(async (r) => {
      if (!r.ok) return;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await r.blob());
      a.download = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "moneypath";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
    });
  });
}
