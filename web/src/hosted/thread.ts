/** The background thread: Python runs here, so the page stays smooth while it works. */
import { startPython } from "./python";

interface Ask { id: number; method: string; path: string; headers: Record<string, string>; body: Uint8Array }
const box = self as unknown as { onmessage: (e: MessageEvent<Ask>) => void; postMessage: (value: unknown) => void };

const ready = (async () => {
  const at = new URL("/py/", self.location.origin).href;
  const [{ loadPyodide }, files] = await Promise.all([
    import(/* @vite-ignore */ `${at}pyodide.mjs`) as Promise<{ loadPyodide: (o: object) => Promise<never> }>,
    fetch(`${at}app.json`).then((r) => { if (!r.ok) throw new Error("app.json is missing"); return r.json() as Promise<Record<string, string>>; }),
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
