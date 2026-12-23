"""Takes in a folder, a ZIP or a GitHub link, and does all work on a private copy.

The code is only read. Nothing in it is installed, imported or run. Somebody's own folder is
written in one place only, `apply`, after they ask for it, and `undo` puts the old files back.
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

from moneypath import policy
from moneypath.fix import apply as write_files
from moneypath.model import ToolError
from moneypath.project import MAX_FILE_BYTES, Project
from moneypath.report import to_dict
from moneypath.scan import scan

from . import proof, risks, tool_proof
from . import repair as repairs
from .discover import LANGUAGES, Found, discover

KEEP = {".py", ".yml", ".yaml", ".tf", ".tfvars"}
SKIP = {".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules", "__pycache__", "site-packages", ".tox", ".mypy_cache",
        ".pytest_cache", "dist", "build", ".next", "vendor", "target", ".idea", ".vscode"}
MAX_UPLOAD = 60_000_000
MAX_COPY = 60_000_000
MAX_FILES = 5_000
MAX_SEEN = 100_000
KEPT = 6  # older checks are deleted
GITHUB = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100}?)"
                    r"(?:\.git)?(?:/tree/([A-Za-z0-9._/-]{1,200}))?/?$")
ID = re.compile(r"^[0-9a-f]{16}$")


class CheckError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _wanted(path: PurePosixPath) -> bool:
    # .env files are never copied: they hold real passwords. What they set is then treated as unknown.
    return path.suffix.lower() in KEEP or path.name == "Dockerfile" or path.name.startswith("Dockerfile.")


@dataclass
class Check:
    id: str
    name: str
    kind: str  # folder | zip | github
    root: Path  # the copy
    source: Path | None = None  # somebody's own folder, only for kind == "folder"
    originals: dict[str, bytes] = field(default_factory=dict)
    found: Found = field(default_factory=Found)
    report: dict | None = None
    doors: list[dict] = field(default_factory=list)
    choice: dict = field(default_factory=dict)
    took_ms: int = 0
    fix: dict | None = None
    risks: list[dict] = field(default_factory=list)  # whose money, and can it be spent twice
    proof: dict[str, str] = field(default_factory=dict)  # tests that show the holes, for people to run
    files: dict[str, bytes] = field(default_factory=dict)  # the fixed files, exactly as they would be written
    applied: dict[str, bytes] = field(default_factory=dict)
    replaced: dict[str, bytes | None] = field(default_factory=dict)  # what was there before, for undo
    lock: threading.Lock = field(default_factory=threading.Lock)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "kind": self.kind, "files_read": len(self.originals),
                "found": self.found.to_dict(), "choice": self.choice, "report": self.report, "doors": self.doors,
                "scan_ms": self.took_ms, "risks": self.risks, "proof": [{"name": n, "text": t, "tests": proof.count(t)} for n, t in self.proof.items()], "fix": self.fix, "can_apply": self.source is not None,
                "applied": bool(self.applied)}


GUARDS = ("authentication", "amount_limit", "approval")


def _place(step: dict) -> dict:
    label = step["label"].replace(" {?}", " ", 1)
    return {"id": step["node"], "service": step["node"].removeprefix("endpoint:").split(" ")[0], "address": label,
            "path": label.split(" ", 1)[1], "file": step["source"]["file"], "line": step["source"]["line"]}


def doors_of(report: dict) -> list[dict]:
    """One row per public address that can reach money, with the state of its three checks.

    Several services may run the same code. The same address in the same line is one row.
    """
    rows: dict[tuple, dict] = {}
    rank = ("SAFE", "UNKNOWN", "UNSAFE")
    for index, route in enumerate(report["routes"] + report["protected_routes"]):
        steps = [s for s in route["steps"] if s["kind"] == "endpoint"]
        if not steps:
            continue
        first, served = _place(steps[0]), {}
        # Later steps point at the call. The address itself is written where its service serves it.
        for edge in report["graph"]["edges"]:
            if edge["label"] == "serves":
                served[edge["to"]] = {"file": edge["file"], "line": edge["line"]}
        row = rows.setdefault((first["address"], first["file"], first["line"]), {
            **first, "ids": [], "services": [], "status": "SAFE", "missing": [], "unconfirmed": [], "routes": [],
            "pays": [], "inner": [], "why": ""})
        for key, value in (("ids", first["id"]), ("services", first["service"]),
                           ("pays", route["steps"][-1]["label"].split(" (")[0])):
            if value not in row[key]:
                row[key].append(value)
        for step in steps[1:]:
            place = {**_place(step), **served.get(step["node"], {})}
            if place not in row["inner"]:
                row["inner"].append(place)
        row["status"] = max(row["status"], route["status"], key=rank.index)
        row["routes"].append(index)
        if route["status"] == "UNKNOWN" and route["uncertain"]:
            row["why"] = f"This is not certain: {'; '.join(route['uncertain'])}."
        row["missing"] = [g for g in GUARDS if g in row["missing"] or g in route["missing_guards"]]
        row["unconfirmed"] = [g for g in GUARDS if (g in row["unconfirmed"] or g in route["unconfirmed_guards"])
                              and g not in row["missing"]]
    for row in rows.values():
        # A page that only shows things, and may not reach money at all, is left alone unless somebody asks.
        row["suggest"] = row["status"] != "SAFE" and not (row["status"] == "UNKNOWN" and row["address"].startswith("GET "))
    order = {"UNSAFE": 0, "UNKNOWN": 1, "SAFE": 2}
    return sorted(rows.values(), key=lambda r: (order[r["status"]], -len(r["missing"]), r["file"], r["line"], r["id"]))


def _room(count: int, total: int) -> None:
    if count > MAX_FILES or total > MAX_COPY:
        raise CheckError("This project is too large to check in one go. Choose a smaller part of it.", 413)


def collect(path: Path) -> tuple[dict[str, bytes], Counter]:
    """The files Jagrith reads, and how many files of each language there are. Links are not followed."""
    files, languages, total, seen = {}, Counter(), 0, 0
    for here, folders, names in os.walk(path, followlinks=False):
        folders[:] = sorted(d for d in folders if d not in SKIP and not (Path(here) / d).is_symlink())
        for name in sorted(names):
            seen += 1
            if seen > MAX_SEEN:
                raise CheckError("This folder holds too many files. Choose a smaller part of the project.", 413)
            full = Path(here) / name
            rel = PurePosixPath(full.relative_to(path).as_posix())
            if language := LANGUAGES.get(rel.suffix.lower()):
                languages[language] += 1
            if not _wanted(rel) or full.is_symlink():
                continue
            size = full.stat().st_size
            if size > MAX_FILE_BYTES:
                continue
            total += size
            _room(len(files) + 1, total)
            files[str(rel)] = full.read_bytes()
    return files, languages


def unpack(data: bytes) -> tuple[dict[str, bytes], Counter]:
    """The same from a ZIP. Nothing is written to disk here, and paths that lead outside are refused."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = [i for i in archive.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        raise CheckError("This is not a ZIP file that can be opened.", 422) from None
    if len(infos) > MAX_SEEN:
        raise CheckError("This ZIP holds too many files.", 413)
    paths = []
    for info in infos:
        path = PurePosixPath(info.filename.replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts or ":" in path.parts[0] or any(c in info.filename for c in "\0<>|?*\""):
            raise CheckError("This ZIP holds a file path that points outside it, so it was refused.", 422)
        paths.append(path)
    tops = {p.parts[0] for p in paths}
    strip = 1 if len(tops) == 1 and all(len(p.parts) > 1 for p in paths) else 0
    files, languages, total, folded = {}, Counter(), 0, set()
    for info, path in zip(infos, paths):
        rel = PurePosixPath(*path.parts[strip:])
        if SKIP & set(rel.parts[:-1]) or rel.parts[0] == "__MACOSX":
            continue
        if language := LANGUAGES.get(rel.suffix.lower()):
            languages[language] += 1
        if not _wanted(rel) or info.file_size > MAX_FILE_BYTES or (info.external_attr >> 28) == 0xA:
            continue
        if str(rel).lower() in folded:
            continue
        folded.add(str(rel).lower())
        _room(len(files) + 1, total + info.file_size)
        try:
            with archive.open(info) as inside:  # the size in the header is only a claim
                content = inside.read(MAX_FILE_BYTES + 1)
        except (RuntimeError, zipfile.BadZipFile, NotImplementedError, EOFError, OSError):
            raise CheckError("A file in this ZIP is damaged or has a password.", 422) from None
        if len(content) > MAX_FILE_BYTES:
            continue
        total += len(content)
        _room(len(files), total)
        files[str(rel)] = content
    return files, languages


class Checks:
    def __init__(self, folder: Path, fetch: Callable[[str], bytes] | None = None):
        self.folder, self.items = folder, {}
        self._fetch = fetch or _download
        self._lock = threading.Lock()

    # -- taking code in ---------------------------------------------------
    def get(self, check_id: str) -> Check:
        found = self.items.get(check_id) if ID.match(check_id) else None
        if found is None:
            raise CheckError("This check is no longer here. Load the code again.", 404)
        return found

    def _new(self, name: str, kind: str, files: dict[str, bytes], languages: Counter, source: Path | None = None) -> Check:
        if not files:
            raise CheckError("There are no Python or setup files in here that Jagrith can read."
                             + (f" It holds {', '.join(k for k, _ in languages.most_common(3))}." if languages else ""), 422)
        check_id = secrets.token_hex(8)
        root = self.folder / check_id / "project"
        root.mkdir(parents=True)
        try:
            for rel, data in files.items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            check = Check(check_id, name, kind, root, source, files)
            check.found = discover(Project(root), dict(languages.most_common()))
            self._first_choice(check)
            if not check.found.problem:
                self._scan(check)
        except OSError as error:
            shutil.rmtree(root.parent, ignore_errors=True)
            raise CheckError(f"The files could not be copied ({error.__class__.__name__}).", 422) from None
        except BaseException:
            shutil.rmtree(root.parent, ignore_errors=True)
            raise
        with self._lock:
            self.items[check_id] = check
            while len(self.items) > KEPT:
                oldest = next(iter(self.items))
                del self.items[oldest]
                shutil.rmtree(self.folder / oldest, ignore_errors=True)
        return check

    def from_folder(self, text: str) -> Check:
        path = Path(text.strip().strip("\"'")).expanduser()
        if not path.is_absolute():
            raise CheckError("Give the whole path, such as D:\\work\\payments.")
        if not path.is_dir():
            raise CheckError("This folder was not found on this computer.", 404)
        path = path.resolve()
        if path == Path(path.anchor) or path == Path.home() or path.is_relative_to(self.folder.resolve()):
            raise CheckError("Choose the folder of one project, not a whole drive or home folder.")
        files, languages = collect(path)
        return self._new(path.name, "folder", files, languages, path)

    def from_zip(self, data: bytes, name: str, kind: str = "zip") -> Check:
        files, languages = unpack(data)
        return self._new(name, kind, files, languages)

    def from_text(self, files: dict[str, str], name: str) -> Check:
        """Code typed or pasted into the page."""
        kept: dict[str, bytes] = {}
        for path, text in files.items():
            place = PurePosixPath(path)
            if not re.fullmatch(r"[\w./-]{1,120}", path) or place.is_absolute() or ".." in place.parts:
                raise CheckError(f"This file name cannot be used: {path[:60]}")
            if _wanted(place):
                kept[str(place)] = text.encode()
        _room(len(kept), sum(map(len, kept.values())))
        return self._new(name, "text", kept, Counter(PurePosixPath(p).suffix for p in kept))

    def from_github(self, link: str) -> Check:
        match = GITHUB.match(link.strip())
        if not match or match[2] in (".", ".."):
            raise CheckError("Give a link such as https://github.com/owner/project")
        owner, project, ref = match[1], match[2], match[3] or "HEAD"
        if ".." in ref:
            raise CheckError("That branch name is not valid.")
        data = self._fetch(f"https://codeload.github.com/{owner}/{project}/zip/{ref}")
        return self.from_zip(data, f"{owner}/{project}", "github")

    # -- scanning ---------------------------------------------------------
    @staticmethod
    def _first_choice(check: Check) -> None:
        payouts = list(dict.fromkeys(c.function for c in check.found.payouts if c.chosen))
        guards = {c.function: c.kind for c in check.found.guards if c.chosen}
        limit = 5_000_000
        if policy.FILE in check.originals:
            try:
                own = policy.load(Project(check.root))
                payouts, guards, limit = sorted(own.functions) or payouts, own.guards or guards, own.max_amount
                check.found.code = {**check.found.code, **own.code}
                check.found.notes.append("Used the project's own moneypath.yaml.")
            except ToolError as error:
                check.found.notes.append(f"The project's own moneypath.yaml could not be used: {error}.")
        check.choice = {"payouts": payouts, "guards": guards, "limit": limit}

    @staticmethod
    def _rules(check: Check) -> str:
        lines = ["version: 1", "payouts:"]
        for name in check.choice["payouts"]:
            homes = check.found.homes.get(name)
            lines += [f"  - {{function: {name}, service: {json.dumps(s)}}}" for s in homes] if homes else [f"  - function: {name}"]
        lines += [f"max_amount_paise: {check.choice['limit']}"]
        if check.choice["guards"]:
            lines += ["guards:"] + [f"  - {{function: {n}, type: {k}}}" for n, k in sorted(check.choice["guards"].items())]
        if check.found.code:
            lines += ["services:"] + [f"  {s}: {{code: {f}}}" for s, f in sorted(check.found.code.items())]
        return "\n".join(lines) + "\n"

    def _scan(self, check: Check) -> None:
        (check.root / policy.FILE).write_text(self._rules(check), "utf-8", newline="\n")
        start = time.perf_counter()
        check.report = to_dict(scan(check.root))
        check.took_ms = round((time.perf_counter() - start) * 1000)
        check.doors, check.fix, check.files = doors_of(check.report), None, {}
        check.risks = risks.find(Project(check.root), policy.load(Project(check.root)), check.doors)
        check.proof = self._proofs(check, policy.load(Project(check.root)), check.doors)

    def _proofs(self, check: Check, rules: policy.Policy, doors: list[dict]) -> dict[str, str]:
        project = Project(check.root)
        return {**proof.write(project, rules, doors, self._callers(check.report)), **tool_proof.write(project, rules, doors)}

    def rescan(self, check: Check, payouts: list[str], guards: dict[str, str], limit: int) -> None:
        with check.lock:
            self._not_applied(check)
            if not payouts:
                raise CheckError("Choose at least one function that moves money.", 422)
            old = check.choice
            check.choice = {"payouts": payouts, "guards": guards, "limit": limit}
            try:
                self._scan(check)
            except ToolError:
                check.choice = old
                raise

    # -- fixing -----------------------------------------------------------
    @staticmethod
    def _callers(report: dict) -> dict[str, list[str]]:
        names = {n["id"]: n["label"] for n in report["graph"]["nodes"]}
        out: dict[str, list[str]] = {}
        for edge in report["graph"]["edges"]:
            if edge["label"] == "calls" and edge["to"].startswith("endpoint:") and edge["from"].startswith("endpoint:"):
                out.setdefault(edge["to"], []).append(names[edge["from"]])
        return {k: sorted(set(v)) for k, v in out.items()}

    def repair(self, check: Check, wanted: list[str] | None = None, checks: list[str] | None = None) -> None:
        """Write the missing checks into a second copy, scan that copy, and report what is still open."""
        with check.lock:
            self._not_applied(check)
            if check.report is None:
                raise CheckError("There is no finished scan to fix.", 409)
            rules = policy.load(Project(check.root))
            picked = [d for d in check.doors if d["status"] != "SAFE" and (d["suggest"] if wanted is None else d["id"] in wanted)]
            asked = set(GUARDS if checks is None else checks)
            made = repairs.repair(Project(check.root), rules, picked, self._callers(check.report), asked, set(check.originals))
            if not made.files:
                check.files, check.fix = {}, {"files": [], "added": [], "left": made.left, "notes": [], "result_after": check.report["result"],
                                              "before": 0, "after": 0, "doors": [], "chosen": [d["id"] for d in picked], "checks": sorted(asked)}
                return
            # The tests come with the fix: they passed for nobody yet, and should pass once it is in place.
            chosen = [{**d, "missing": [g for g in d["missing"] if g in asked]} for d in picked]
            made.files.update(self._proofs(check, rules, chosen))
            work = check.root.parent / "fixed"
            shutil.rmtree(work, ignore_errors=True)
            shutil.copytree(check.root, work)
            write_files(made.files, work)
            kinds = {"moneypath_login": "authentication", "moneypath_approval": "approval", "moneypath_approval_tool": "approval",
                     "moneypath_approval_tool_async": "approval"}
            guards = dict(check.choice["guards"])
            for name, text in made.files.items():
                if name.endswith((proof.FILE, tool_proof.FILE)):
                    continue
                for name in re.findall(r"\bmoneypath_(?:login|approval(?:_tool(?:_async)?)?|amount_limit\w*)\b", text):
                    guards[name] = kinds.get(name, "amount_limit")
            old = check.choice
            check.choice = {**old, "guards": guards}
            try:
                (work / policy.FILE).write_text(self._rules(check), "utf-8", newline="\n")
            finally:
                check.choice = old
            report = to_dict(scan(work))
            after = {d["id"]: d for d in doors_of(report)}
            before = {name: self._text(check.originals.get(name)) for name in made.files}
            check.files = {name: self._bytes(text, check.originals.get(name)) for name, text in made.files.items()}
            diffs = repairs.patch(before, made.files)
            doors = []
            for door in check.doors:
                now = after.get(door["id"], {"status": "SAFE", "missing": [], "unconfirmed": [], "why": ""})
                if door["status"] == "UNSAFE" and now["status"] == "UNKNOWN" and now["why"]:
                    now = {**now, "why": f"No longer open to strangers for certain, but Jagrith cannot rule out another way in. {now['why']}"}
                doors.append({"id": door["id"], "address": door["address"], "before": door["status"], "after": now["status"],
                              "missing": now["missing"], "unconfirmed": now["unconfirmed"], "why": now["why"]})
            words = {d["address"]: {repairs.LABEL[g] for g in (*d["missing"], *d["unconfirmed"])} for d in doors}
            check.fix = {
                "files": [{"name": n, "new": n not in check.originals, "patch": diffs[n]} for n in sorted(diffs)],
                "added": [{"door": d, "checks": c} for d, c in made.added.items()],
                "left": [item for item in made.left if item["check"] in words.get(item["door"], ())],  # not if closed elsewhere
                "notes": made.notes, "result_after": report["result"],
                "before": sum(d["before"] != "SAFE" for d in doors), "after": sum(d["after"] != "SAFE" for d in doors),
                "doors": doors, "chosen": [d["id"] for d in picked], "checks": sorted(asked),
            }

    @staticmethod
    def _text(data: bytes | None) -> str | None:
        return None if data is None else data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")

    @staticmethod
    def _bytes(text: str, old: bytes | None) -> bytes:
        """Keep the line endings and the byte mark that the file had."""
        if old is None:
            return text.encode()
        if b"\r\n" in old:
            text = text.replace("\n", "\r\n")
        return (b"\xef\xbb\xbf" if old.startswith(b"\xef\xbb\xbf") else b"") + text.encode()

    def archive(self, check: Check, tests: bool = False) -> bytes:
        """The fixed files, or only the tests that show the holes."""
        if tests and not check.proof:
            raise CheckError("There is nothing to prove here.", 409)
        if not tests:
            self._has_fix(check)
        files = {n: t.encode() for n, t in check.proof.items()} if tests else check.files
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as store:
            for name in sorted(files):
                store.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), files[name])
        return out.getvalue()

    def whole_patch(self, check: Check) -> str:
        self._has_fix(check)
        return "".join(f["patch"] for f in check.fix["files"])

    # -- writing to somebody's own folder ---------------------------------
    def apply(self, check: Check) -> None:
        with check.lock:
            self._has_fix(check)
            self._not_applied(check)
            source = self._source(check)
            before = {n: check.originals.get(n) for n in check.files}
            for name in check.files:  # somebody may have unpacked and run our tests first
                path = self._inside(source, name)
                if name.endswith((proof.FILE, tool_proof.FILE)) and path.is_file() and any(m.encode() in path.read_bytes() for m in proof.MARKS):
                    before[name] = path.read_bytes()
            self._same(source, before,
                       "changed since the check, so nothing was written. Load the folder again.")
            backup = check.root.parent / "backup"
            for name in check.files:
                if name in check.originals:
                    (backup / name).parent.mkdir(parents=True, exist_ok=True)
                    (backup / name).write_bytes(check.originals[name])
            self._write(source, check.files, before)
            check.applied, check.replaced = dict(check.files), before

    def undo(self, check: Check) -> None:
        with check.lock:
            if not check.applied:
                raise CheckError("There is nothing to undo.", 409)
            source = self._source(check)
            self._same(source, check.applied, "was edited after the fix, so nothing was undone. Your edits are safe.")
            self._write(source, check.replaced, check.applied)
            check.applied = {}

    @staticmethod
    def _inside(source: Path, name: str) -> Path:
        path = source / name
        if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
            raise CheckError(f"{name} leads outside the project, so nothing was written.", 409)
        return path

    def _same(self, source: Path, wanted: dict[str, bytes | None], why: str) -> None:
        for name, data in wanted.items():
            path = self._inside(source, name)
            now = path.read_bytes() if path.is_file() else None
            if now != data:
                raise CheckError(f"{name} {why}", 409)

    def _write(self, source: Path, files: dict[str, bytes | None], before: dict[str, bytes | None]) -> None:
        """All files or none: if one cannot be written, the ones already written are put back."""
        done: list[str] = []
        fresh = [d for d in dict.fromkeys((source / n).parent for n in files) if not d.exists()]  # the folder for the tests
        gone = [(source / n).parent for n, data in files.items() if data is None and PurePosixPath(n).parent.name == "tests"]
        try:
            for folder in fresh:
                folder.mkdir()
            for name, data in files.items():
                self._put(self._inside(source, name), data)
                done.append(name)
        except OSError as error:
            for name in done:
                self._put(source / name, before[name])
            self._tidy(fresh)
            raise CheckError(f"A file could not be written ({error.__class__.__name__}). Everything was put back.", 409) from None
        self._tidy(gone)

    @staticmethod
    def _tidy(folders: list[Path]) -> None:
        """Remove folders that are empty now. A folder with anything in it stays."""
        for folder in folders:
            try:
                folder.rmdir()
            except OSError:
                pass

    @staticmethod
    def _put(path: Path, data: bytes | None) -> None:
        if data is None:
            path.unlink(missing_ok=True)
            return
        fresh = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
        try:
            fresh.write_bytes(data)
            if path.exists():
                shutil.copymode(path, fresh)
            os.replace(fresh, path)
        finally:
            fresh.unlink(missing_ok=True)

    @staticmethod
    def _source(check: Check) -> Path:
        if check.source is None:
            raise CheckError("Only a folder on this computer can be changed. Download the fixed files instead.", 409)
        return check.source

    @staticmethod
    def _has_fix(check: Check) -> None:
        if not check.files:
            raise CheckError("There are no fixed files yet.", 409)

    @staticmethod
    def _not_applied(check: Check) -> None:
        if check.applied:
            raise CheckError("The fix is already in your folder. Undo it, or load the folder again.", 409)

    # -- showing code -----------------------------------------------------
    def code(self, check: Check, file: str, line: int, around: int = 9) -> dict:
        if file not in check.originals:
            raise CheckError("This file is not part of the check.", 404)
        lines = (self._text(check.originals[file]) or "").split("\n")
        first = max(1, min(line, len(lines)) - around)
        return {"file": file, "line": line, "first": first, "lines": [t[:400] for t in lines[first - 1:line + around]]}


def _download(url: str) -> bytes:
    """Fetch one file from GitHub, and stop if it grows too large."""
    import httpx  # only needed here, so that the command line tool works without it
    data = bytearray()
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=False, headers={"User-Agent": "moneypath"}) as reply:
            if reply.status_code == 404:
                raise CheckError("GitHub has no public project, branch or pull request with that name.", 404)
            if reply.status_code in (403, 429):
                raise CheckError("GitHub allows only so many questions an hour from one computer. Try again later.", 429)
            if reply.status_code != 200:
                raise CheckError(f"GitHub answered with an error ({reply.status_code}). Try again later.", 502)
            for piece in reply.iter_bytes():
                data += piece
                if len(data) > MAX_UPLOAD:
                    raise CheckError("This project is larger than 60 MB. Download it and choose a part of it.", 413)
    except httpx.HTTPError:
        raise CheckError("GitHub could not be reached. Check the internet connection.", 502) from None
    return bytes(data)
