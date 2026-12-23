/** Builds the hosted site into cloud/site: node cloud/build.mjs
 *
 *  The website, Python for the browser, and the Jagrith files. Every downloaded package is compared with the
 *  fingerprint in Pyodide's own list. At the end the API is started once, which tests it and makes the ready answers.
 */
import { execSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url)), root = join(here, ".."), web = join(root, "web"), site = join(here, "site"), py = join(site, "py");
// Cloudflare starts from a fresh copy of the project, without the website's packages.
if (!existsSync(join(web, "node_modules/vite"))) execSync("npm ci --no-audit --no-fund", { cwd: web, stdio: "inherit" });

const from = (name) => import(pathToFileURL(join(web, "node_modules", name)).href);
const { build } = await from("vite/dist/node/index.js");

const app = {};
const add = (folder) => {
  for (const f of readdirSync(join(root, folder), { recursive: true, withFileTypes: true })) {
    const name = relative(root, join(f.parentPath, f.name)).replaceAll("\\", "/");
    if (f.isFile() && /\.(py|ya?ml|json|tf|tfvars|txt|toml)$/.test(name) && !/__pycache__|\/tests\/|\.env/.test(name)) app[name] = readFileSync(join(root, name), "utf8");
  }
};
["engine/moneypath", "check/moneypath_check", "api/moneypath_api", "permit/moneypath_permit", "demo", "benchmark/results"].forEach(add);
// Its name changes with its content. Under one fixed name browsers kept the old Python for a day, and a new page got answers from an old program.
const appFile = `app-${createHash("sha256").update(JSON.stringify(app)).digest("hex").slice(0, 12)}.json`;

rmSync(site, { recursive: true, force: true });
process.env.VITE_HOSTED = "1";
process.env.VITE_APP_FILE = appFile;
await build({ root: web, configFile: join(web, "vite.config.ts"), logLevel: "warn", build: { outDir: site, emptyOutDir: true }, worker: { format: "es" } });

mkdirSync(py, { recursive: true });
const core = join(web, "node_modules/pyodide");
for (const f of ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) copyFileSync(join(core, f), join(py, f));

writeFileSync(join(py, appFile), JSON.stringify(app));

// The background thread and this build use the same code, so build that file once for Node as well.
const work = join(here, ".build");
await build({ root: web, configFile: false, logLevel: "warn", build: { outDir: work, emptyOutDir: true, lib: { entry: { python: join(web, "src/hosted/python.ts"), server: join(web, "src/hosted/server.ts") }, formats: ["es"] } } });
const { PACKAGES, startPython } = await import(pathToFileURL(join(work, "python.js")).href);

const { version } = JSON.parse(readFileSync(join(core, "package.json"), "utf8")), { packages } = JSON.parse(readFileSync(join(py, "pyodide-lock.json"), "utf8"));
const wanted = new Set(), need = (name) => { const p = packages[name.toLowerCase().replaceAll("_", "-")] ?? packages[name]; if (p && !wanted.has(p)) { wanted.add(p); p.depends.forEach(need); } };
PACKAGES.forEach(need);
const cache = join(here, ".packages");
mkdirSync(cache, { recursive: true });
await Promise.all([...wanted].map(async (p) => {
  const kept = join(cache, p.file_name), right = (data) => createHash("sha256").update(data).digest("hex") === p.sha256;
  let data = existsSync(kept) ? readFileSync(kept) : null;
  if (!data || !right(data)) {
    const got = await fetch(`https://cdn.jsdelivr.net/pyodide/v${version}/full/${p.file_name}`);
    if (!got.ok) throw new Error(`Could not download ${p.file_name}: ${got.status}`);
    data = Buffer.from(await got.arrayBuffer());
    if (!right(data)) throw new Error(`${p.file_name} is not the file that Pyodide lists`);
    writeFileSync(kept, data);
  }
  writeFileSync(join(py, p.file_name), data);
}));

const { loadPyodide } = await import(pathToFileURL(join(core, "pyodide.mjs")).href);
const ask = await startPython(await loadPyodide({ packageCacheDir: cache }), app);
const ready = join(site, "ready");
mkdirSync(ready);
const EXAMPLES = ["risky", "lost-login", "raised-limit", "late-check", "someone-else", "harmless"];
for (const path of ["/results", "/outside", "/demo?system=compose", "/demo?system=cloud", "/permits", ...EXAMPLES.map((n) => `/review/example/${n}`)]) {
  const reply = await ask("GET", `/api${path}`, {}, new Uint8Array());
  if (reply.status !== 200) throw new Error(`${path} answered ${reply.status}`);
  writeFileSync(join(ready, `${path.slice(1).replace(/\W+/g, "-")}.json`), reply.body);
}
copyFileSync(join(here, "_headers"), join(site, "_headers"));

const files = readdirSync(site, { recursive: true, withFileTypes: true }).filter((f) => f.isFile()).map((f) => join(f.parentPath, f.name));
const big = files.filter((f) => statSync(f).size > 25 * 1024 * 1024);
if (big.length) throw new Error(`Cloudflare takes files up to 25 MB: ${big}`);
console.log(`Built cloud/site: ${files.length} files, ${(files.reduce((n, f) => n + statSync(f).size, 0) / 1e6).toFixed(1)} MB. The API started and answered.`);
process.exit(0);
