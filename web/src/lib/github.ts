/** Asks GitHub directly from this page about public projects. GitHub allows 60 questions an hour without an account. */
export interface Pull { number: number; title: string; html_url: string; state: "open" | "closed"; draft?: boolean; merged_at: string | null; updated_at: string; user: { login: string } | null; head: { sha: string }; base: { sha: string } }

const REPO = /^(?:https?:\/\/)?(?:www\.)?(?:github\.com\/)?([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]{1,100}?)(?:\.git)?(?:\/(?:pulls?|tree|issues).*)?\/?$/;
const PULL = /^(?:https?:\/\/)?(?:www\.)?github\.com\/([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9._-]{1,100})\/pull\/([0-9]{1,9})(?:\/[a-z]*)?\/?(?:[?#].*)?$/;
const plain = (name: string) => !/^\.{1,2}$/.test(name);

/** owner/project, from a link or from exactly that. */
export function repoOf(text: string): string | null {
  const m = REPO.exec(text.trim());
  return m && plain(m[2]!) ? `${m[1]}/${m[2]}` : null;
}
export function pullOf(text: string): { repo: string; number: string } | null {
  const m = PULL.exec(text.trim());
  return m && plain(m[2]!) ? { repo: `${m[1]}/${m[2]}`, number: m[3]! } : null;
}

export class TooMany extends Error { constructor(public until: number) { super(`GitHub answers 60 questions an hour without an account, and those are used up. It goes on at ${new Date(until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.`); } }

export async function askGithub<T>(path: string): Promise<T> {
  let reply: Response;
  try { reply = await fetch(`https://api.github.com/repos/${path}`, { headers: { Accept: "application/vnd.github+json" }, cache: "no-cache", credentials: "omit", referrerPolicy: "no-referrer" }); }
  catch { throw new Error("GitHub cannot be reached from here."); }
  if ((reply.status === 403 || reply.status === 429) && (reply.headers.get("x-ratelimit-remaining") === "0" || reply.headers.get("retry-after")))
    throw new TooMany(Number(reply.headers.get("x-ratelimit-reset")) * 1000 || Date.now() + 3_600_000);
  if (reply.status === 404) throw new Error("GitHub has no public project at this link.");
  if (!reply.ok) throw new Error(`GitHub did not answer (${reply.status}). Try again later.`);
  return await reply.json() as T;
}

export const pullsOf = (repo: string) => askGithub<Pull[]>(`${repo}/pulls?state=all&sort=updated&direction=desc&per_page=12`);
