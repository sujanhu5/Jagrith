import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LivePulls } from "../components/LivePulls";
import { LiveRoom } from "../components/LiveRoom";
import { pullOf, repoOf } from "../lib/github";
import { inviteLink, invited } from "../lib/live";
import { ago } from "../lib/time";
import { pull } from "./data";

const one = (number: number, sha: string, more = {}) => ({ number, title: `Change ${number}`, html_url: `https://github.com/o/p/pull/${number}`, state: "open", merged_at: null, updated_at: new Date().toISOString(), user: { login: "x" }, head: { sha }, base: { sha: "b".repeat(40) }, ...more });
afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); location.hash = ""; });

describe("links", () => {
  it("reads projects and pull requests, and nothing else", () => {
    for (const good of ["https://github.com/o/p", "o/p", "github.com/o/p.git", "https://www.github.com/o/p/pulls", " https://github.com/o/p/pull/3 "]) expect(repoOf(good)).toBe("o/p");
    for (const bad of ["", "o", "https://evil.example/o/p", "o/..", "https://github.com/o/p/../../x/y?", "o/p/q"]) expect(repoOf(bad)).toBeNull();
    expect(pullOf("https://github.com/o/p/pull/12/files")).toEqual({ repo: "o/p", number: "12" });
    for (const bad of ["https://github.com/o/p", "https://evil.example/o/p/pull/1", "https://github.com/o/../pull/1"]) expect(pullOf(bad)).toBeNull();
  });
  it("opens a room only with both long secrets", () => {
    const pass = { room: "a".repeat(24), token: "b".repeat(48), name: "x" };
    expect(invited(new URL(inviteLink(pass)).hash)).toEqual({ room: pass.room, token: pass.token });
    for (const bad of ["", "#room=x.y", `#room=${"a".repeat(24)}`, `#room=${"a".repeat(24)}.${"z".repeat(48)}`]) expect(invited(bad)).toBeNull();
  });
  it("says how long ago", () => expect([0, 30_000, 90_000, 7_200_000, 90_000_000, 200_000_000].map((ms) => ago(0, ms))).toEqual(["just now", "30 s ago", "1 min ago", "2 h ago", "1 day ago", "2 days ago"]));
});

describe("live pull requests", () => {
  const start = async (github: () => Response) => {
    const checked: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (at: string, init?: RequestInit) => {
      if (at.startsWith("https://api.github.com/")) return github();
      checked.push((JSON.parse(init!.body as string) as { link: string }).link);
      return Response.json(pull);
    }));
    render(<LivePulls />);
    fireEvent.change(screen.getByLabelText("Public GitHub project"), { target: { value: "https://github.com/o/p" } });
    fireEvent.click(screen.getByRole("button", { name: "Start watching" }));
    return checked;
  };
  const lookAgain = () => act(async () => { document.dispatchEvent(new Event("visibilitychange")); await new Promise((r) => setTimeout(r, 30)); });
  it("checks what is new by itself, and leaves the old ones to you", async () => {
    let list = [one(1, "a".repeat(40))];
    const checked = await start(() => Response.json(list));
    expect(await screen.findByText("Change 1")).toBeVisible();
    await lookAgain();
    expect(checked).toEqual([]);
    list = [one(2, "c".repeat(40)), one(1, "d".repeat(40)), one(3, "e".repeat(40), { state: "closed" })]; // one is new, one has new work, one is closed
    await lookAgain();
    expect(await screen.findByRole("button", { name: "Show the result for number 1" })).toBeVisible();
    expect(checked).toEqual(["https://github.com/o/p/pull/2", "https://github.com/o/p/pull/1"]);
    expect(screen.getByRole("article")).toHaveTextContent("/refund/quick");
  });
  it("waits when GitHub has had enough, and says until when", async () => {
    let asked = 0;
    await start(() => { asked++; return new Response("{}", { status: 403, headers: { "x-ratelimit-remaining": "0", "x-ratelimit-reset": String(Math.round(Date.now() / 1000) + 600) } }); });
    expect(await screen.findByRole("alert")).toHaveTextContent(/60 questions an hour.*goes on at/);
    await lookAgain();
    expect(asked).toBe(1);
  });
});

describe("the page of a live room", () => {
  class Line { static all: Line[] = []; readyState = 1; sent: Record<string, unknown>[] = []; onopen?: () => void; onmessage?: (e: { data: string }) => void; onclose?: (e: { code: number; reason: string }) => void;
    constructor(public url: string) { Line.all.push(this); } send(t: string) { this.sent.push(JSON.parse(t)); } close() { /* nothing */ } }
  const payout = { id: 4, recipient: "Quick Cash Desk", amount_paise: 3_200_000, status: "paused", reasons: [{ rule: "large_amount", text: "Too much." }], needs: 2, source: "Your app", created_ms: 0, done_ms: null, answers: [], yours: false };
  const rules = { large_amount_paise: 2_500_000, new_recipient_paise: 500_000, speed_count: 5, total_paise: 10_000_000 };
  it("joins by a link, takes the secret out of the address, and answers", async () => {
    Line.all = []; vi.stubGlobal("WebSocket", Line);
    location.hash = `#room=${"a".repeat(24)}.${"b".repeat(48)}`;
    render(<LiveRoom />);
    expect(location.hash).toBe("");
    fireEvent.change(screen.getByLabelText("Your name in the room"), { target: { value: "Ravi" } });
    fireEvent.click(screen.getByRole("button", { name: "Join" }));
    const line = Line.all.at(-1)!;
    expect(line.url).toMatch(/^ws.*\/api\/live\/a{24}\/socket$/);
    act(() => line.onopen!());
    expect(line.sent[0]).toMatchObject({ do: "join", token: "b".repeat(48), name: "Ravi" });
    const hear = (p: object) => act(() => line.onmessage!({ data: JSON.stringify({ now_ms: Date.now(), people: [{ name: "Ravi", you: true }], rules, ruled_by: "Priya", payouts: [p] }) }));
    hear(payout);
    expect(document.title).toMatch(/^\(1\)/);
    expect(screen.queryByText("Connect your own app")).not.toBeInTheDocument(); // a guest has no app key
    fireEvent.click(screen.getByRole("button", { name: "Approve ₹32,000 to Quick Cash Desk" }));
    expect(line.sent.at(-1)).toEqual({ do: "answer", payout: 4, yes: true });
    hear({ ...payout, yours: true, answers: [{ name: "Ravi", yes: true, at_ms: 1 }] });
    expect(screen.getByText(/Somebody else has to agree/)).toBeVisible();
    fireEvent.change(screen.getByLabelText("Who gets it"), { target: { value: "Nova" } });
    fireEvent.change(screen.getByLabelText("Amount in rupees"), { target: { value: "4,999.50" } });
    fireEvent.click(screen.getByRole("button", { name: "Ask to pay" }));
    expect(line.sent.at(-1)).toMatchObject({ do: "test", recipient: "Nova", amount_paise: 499_950 });
    fireEvent.change(screen.getByLabelText("Two people from (rupees)"), { target: { value: "1,000" } });
    fireEvent.click(screen.getByRole("button", { name: "Use these rules" }));
    expect(line.sent.at(-1)).toEqual({ do: "rules", rules: { ...rules, large_amount_paise: 100_000 } });
    act(() => line.onclose!({ code: 4001, reason: "This link does not open the room." }));
    expect(screen.getByRole("alert")).toHaveTextContent("does not open the room");
  });
});
