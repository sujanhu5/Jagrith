/** The background thread: Python runs here, so the page stays smooth while it works. */
import { startPython } from "./python";

interface Ask { id: number; method: string; path: string; headers: Record<string, string>; body: Uint8Array }
const box = self as unknown as { onmessage: (e: MessageEvent<Ask>) => void; postMessage: (value: unknown) => void };

/** The files of Jagrith. While a new version goes online they can be missing for a moment, so ask again. */
async function load(address: string, tries = 5): Promise<Record<string, string>> {
  const got = await fetch(address).catch(() => null);
  if (got?.ok) return got.json() as Promise<Record<string, string>>;
  if (tries < 1) throw new Error("The files of Jagrith are missing");
  await new Promise((r) => setTimeout(r, 2000));
  return load(address, tries - 1);
}

const ready = (async () => {
  const at = new URL("/py/", self.location.origin).href;
  const [{ loadPyodide }, files] = await Promise.all([
    import(/* @vite-ignore */ `${at}pyodide.mjs`) as Promise<{ loadPyodide: (o: object) => Promise<never> }>,
    load(at + import.meta.env.VITE_APP_FILE),
  ]);
  return startPython(await loadPyodide({ indexURL: at }), files);
})();
ready.then(() => box.postMessage({ ready: true }), (e: unknown) => box.postMessage({ failed: String(e) }));

let line: Promise<unknown> = Promise.resolve(); // one request at a time, in order
box.onmessage = ({ data }) => {
  line = line.then(async () => {
    try {
      box.postMessage({ id: data.id, ...(await (await ready)(data.method, data.path, data.headers, data.body)) });
    } catch (e) { box.postMessage({ id: data.id, error: String(e) }); }
  });
};
