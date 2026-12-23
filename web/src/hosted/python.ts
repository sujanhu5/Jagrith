/** Loads Python and the MoneyPath API. Used by the background thread of the hosted site, and by its build to test it. */
interface Py {
  loadPackage: (names: string[], options: object) => Promise<unknown>;
  FS: { mkdirTree: (path: string) => void; writeFile: (path: string, text: string) => void };
  runPython: (code: string) => unknown;
  toPy: (value: unknown) => unknown;
}
type Proxy = { toJs: (options: object) => unknown; destroy: () => void };
export interface Reply { status: number; headers: Record<string, string>; body: Uint8Array }
export const PACKAGES = ["fastapi", "pyyaml", "cryptography", "hashlib", "sqlite3", "httpx"];

export async function startPython(py: Py, files: Record<string, string>) {
  await py.loadPackage(PACKAGES, { messageCallback: () => undefined });
  for (const [name, text] of Object.entries(files)) {
    py.FS.mkdirTree(`/app/${name}`.replace(/\/[^/]*$/, ""));
    py.FS.writeFile(`/app/${name}`, text);
  }
  py.FS.mkdirTree("/data");
  const ask = py.runPython(`
import sys
sys.path[:0] = ["/app/engine", "/app/check", "/app/api", "/app/permit"]
from moneypath_api.in_browser import start
_ask = start("/app", "/data")
async def _call(method, path, headers, body):
    return await _ask(method, path, headers, body.to_bytes() if hasattr(body, "to_bytes") else bytes(body))
_call`) as (method: string, path: string, headers: unknown, body: unknown) => Promise<Proxy>;
  return async (method: string, path: string, headers: Record<string, string>, body: Uint8Array): Promise<Reply> => {
    const out = await ask(method, path, py.toPy(headers), body);
    const [status, answered, bytes] = out.toJs({ dict_converter: Object.fromEntries, create_proxies: false }) as [number, Record<string, string>, Uint8Array];
    out.destroy();
    return { status, headers: answered, body: bytes };
  };
}
