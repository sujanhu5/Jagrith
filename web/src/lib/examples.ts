import list from "../../../demo/examples/examples.json";

export interface Tweak { name: string; file: string; find: string; replace: string; result: "SAFE" | "UNSAFE" }
export interface Example { id: string; title: string; about: string; result: "SAFE" | "UNSAFE"; look: string; files: Record<string, string>; tweaks: Tweak[] }

// The same files that a test checks in Python. They come with the page, so they show at once.
const texts = import.meta.glob("../../../demo/examples/**/*.{py,yml,yaml}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
export const EXAMPLES: Example[] = (list as (Omit<Example, "files"> & { files: string[] })[]).map((e) => ({
  ...e, files: Object.fromEntries(e.files.map((f) => [f, texts[`../../../demo/examples/${e.id}/${f}`]!.replaceAll("\r\n", "\n")])),
}));

export const EMPTY: Example = {
  id: "own", title: "Your own code", about: "Write or paste it here. Add more files if your project has them.", result: "UNSAFE", look: "main.py", tweaks: [],
  files: { "main.py": `from fastapi import FastAPI

app = FastAPI()


def send_payout(account: str, amount: int):
    ...  # your bank or payment provider


@app.post("/payout")
def payout(account: str, amount: int):
    send_payout(account, amount)
    return {"ok": True}
` },
};
