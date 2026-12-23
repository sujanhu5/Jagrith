"""FastAPI app. Listens on this computer only and uses fake data only."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.middleware.trustedhost import TrustedHostMiddleware

from moneypath import __version__
from moneypath.model import ToolError

from .brake import MAX_PAISE, Brake, BrakeError
from moneypath_check import pulls
from moneypath_check.workspace import MAX_UPLOAD, CheckError, Checks

from . import model, permits
from .desk import Desk, DeskError
from .demo import SYSTEMS, Demo, DemoError
from .testshop import NAME as SHOP_NAME, TestShop

ROOT = Path(os.environ.get("MONEYPATH_ROOT") or Path(__file__).resolve().parents[2])
ACCOUNT = "paynest-demo"
HISTORY = [("Asha Traders", 180_000), ("Kiran Print House", 420_000), ("Meera Logistics", 950_000)]
Name = Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChangeIn(Strict):
    system: Literal["cloud", "compose"] = "cloud"
    change_ids: Annotated[list[Annotated[str, Field(max_length=60)]], Field(min_length=1, max_length=6)]


class AttemptIn(Strict):
    attempt_id: Annotated[str, Field(max_length=60)]


class PayoutIn(Strict):
    recipient: Name
    amount_paise: Annotated[StrictInt, Field(gt=0, le=MAX_PAISE)]
    requested_by: Name = "merchant login"


Function = Annotated[str, Field(max_length=300, pattern=r"^[^\W\d]\w*(\.[^\W\d]\w*)?$")]


class FolderIn(Strict):
    path: Annotated[str, Field(min_length=1, max_length=1000)]


class LinkIn(Strict):
    link: Annotated[str, Field(min_length=1, max_length=400)]


class TextIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    files: Annotated[dict[Annotated[str, Field(max_length=120)], Annotated[str, Field(max_length=200_000)]], Field(min_length=1, max_length=40)]


class ChoiceIn(Strict):
    payouts: Annotated[list[Function], Field(min_length=1, max_length=100)]
    guards: Annotated[dict[Function, Literal["authentication", "amount_limit", "approval"]], Field(max_length=100)]
    limit: Annotated[StrictInt, Field(gt=0, le=10**15)]


class FixIn(Strict):
    """Which addresses to protect, and with what. None means what Jagrith suggests."""
    doors: Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=2000)] | None = None
    checks: list[Literal["authentication", "amount_limit", "approval"]] | None = None


def from_this_site(x_moneypath: Annotated[str, Header()] = "") -> None:
    """Another website cannot send this header, so it cannot make this program read or write files."""
    if x_moneypath != "1":
        raise HTTPException(403, "This request did not come from the Jagrith page")


Pin = Annotated[str, Field(min_length=6, max_length=100)]


class PersonIn(Strict):
    name: Name
    pin: Pin
    by: Annotated[str, Field(max_length=80)] = ""
    by_pin: Annotated[str, Field(max_length=100)] = ""


class AppIn(Strict):
    name: Name
    unit: Literal["paise", "rupees"]
    mode: Literal["always", "unusual"]
    by: Name
    by_pin: Annotated[str, Field(max_length=100)]


class DecisionIn(Strict):
    name: Name
    pin: Annotated[str, Field(max_length=100)]
    approve: StrictBool


class TryIn(Strict):
    recipient: Name
    amount_paise: Annotated[StrictInt, Field(gt=0, le=MAX_PAISE)]


class CallIn(Strict):
    id: Annotated[str, Field(max_length=100)]
    name: Annotated[str, Field(max_length=100)]
    args: dict


class MessageIn(Strict):
    role: Literal["user", "assistant", "tool", "event"]
    content: Annotated[str, Field(max_length=4000)]
    id: Annotated[str, Field(max_length=100)] = ""
    name: Annotated[str, Field(max_length=100)] = ""
    calls: Annotated[list[CallIn], Field(max_length=10)] = []


class ChatIn(Strict):
    system: Annotated[str, Field(max_length=4000)]
    tools: Annotated[list[dict], Field(max_length=20)]
    messages: Annotated[list[MessageIn], Field(min_length=1, max_length=100)]


class ReviewIn(Strict):
    reviewer: Name
    approve: StrictBool


def create_app(root: Path = ROOT, db_path: Path | None = None, brake: Brake | None = None,
               checks: Checks | None = None) -> FastAPI:
    app = FastAPI(title="Jagrith API", version=__version__)
    # Stops other websites from reaching this local API through a misleading host name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    db_path = db_path or Path(os.environ.get("MONEYPATH_DB") or root / "data" / "brake.db")
    data = db_path.parent
    demos = {name: Demo(root / "demo", name) for name in SYSTEMS}
    brake = brake or Brake(db_path)
    checks = checks or Checks(data / "checks")
    desk = Desk(data / "desk")
    shop = TestShop(desk)
    if not brake.list(ACCOUNT, 1):
        brake.reset(ACCOUNT, HISTORY)

    @app.exception_handler(ToolError)
    def tool_error(_: Request, error: ToolError) -> JSONResponse:
        return JSONResponse({"detail": f"The scan could not run: {error}"}, 500)

    @app.exception_handler(DemoError)
    def demo_error(_: Request, error: DemoError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(CheckError)
    def check_error(_: Request, error: CheckError) -> JSONResponse:
        return JSONResponse({"detail": error.message}, error.status)

    @app.exception_handler(DeskError)
    def desk_error(_: Request, error: DeskError) -> JSONResponse:
        return JSONResponse({"detail": error.message}, error.status)

    @app.exception_handler(BrakeError)
    def brake_error(_: Request, error: BrakeError) -> JSONResponse:
        return JSONResponse({"detail": error.message}, error.status)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__}

    @app.get("/api/demo")
    def demo_options(system: Literal["cloud", "compose"] = "cloud") -> dict:
        demo = demos[system]
        return {"company": "PayNest (fictional)", "system": system,
                "systems": [{"id": name, "title": title} for name, (title, _, _) in SYSTEMS.items()],
                "changes": demo.options(), "baseline": demo.baseline()}

    def known(body: ChangeIn) -> list[str]:
        ids = list(dict.fromkeys(body.change_ids))
        if any(i not in demos[body.system].changes for i in ids):
            raise HTTPException(404, "There is no such demo change")
        return ids

    @app.post("/api/demo/scan")
    def demo_scan(body: ChangeIn) -> dict:
        return demos[body.system].scan(known(body))

    @app.post("/api/demo/fix")
    def demo_fix(body: ChangeIn) -> dict:
        return demos[body.system].fix(known(body))

    @app.get("/api/permits")
    def permit_lab() -> dict:
        return permits.describe()

    @app.post("/api/permits/try")
    def permit_try(body: AttemptIn) -> dict:
        if body.attempt_id not in permits.BY_ID:
            raise HTTPException(404, "There is no such attempt")
        return permits.attempt(body.attempt_id)

    own = [Depends(from_this_site)]

    @app.post("/api/check/folder", dependencies=own)
    def check_folder(body: FolderIn) -> dict:
        return checks.from_folder(body.path).to_dict()

    @app.post("/api/check/github", dependencies=own)
    def check_github(body: LinkIn) -> dict:
        return checks.from_github(body.link).to_dict()

    @app.post("/api/check/text", dependencies=own)
    def check_text(body: TextIn) -> dict:
        return checks.from_text(body.files, body.name).to_dict()

    @app.post("/api/check/zip", dependencies=own)
    async def check_zip(request: Request, name: Annotated[str, Field(max_length=200)] = "Uploaded project") -> dict:
        data = bytearray()
        async for piece in request.stream():
            data += piece
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "This ZIP is larger than 60 MB")
        return (await run_in_threadpool(checks.from_zip, bytes(data), name.removesuffix(".zip"))).to_dict()

    @app.post("/api/review/github", dependencies=own)
    def review_pull(body: LinkIn) -> dict:
        return pulls.from_github(body.link)

    @app.post("/api/review/zips", dependencies=own)
    async def review_zips(request: Request, first: Annotated[int, Query(gt=0, le=MAX_UPLOAD)], name: Annotated[str, Query(max_length=200)],
                          title: Annotated[str, Query(max_length=400)] = "") -> dict:
        """The body is the old version, `first` bytes long, and then the new one."""
        data = bytearray()
        async for piece in request.stream():
            data += piece
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, "These two versions are larger than 60 MB")
        if len(data) <= first:
            raise HTTPException(422, "The new version is missing")
        return await run_in_threadpool(pulls.from_zips, bytes(data[:first]), bytes(data[first:]), name, title)

    @app.get("/api/review/example/{name}")
    def review_example(name: Literal["risky", "lost-login", "raised-limit", "late-check", "someone-else", "harmless"]) -> dict:
        return pulls.example(root / "demo" / "pull-request", name)

    @app.get("/api/check/{check_id}")
    def check_state(check_id: str) -> dict:
        return checks.get(check_id).to_dict()

    @app.get("/api/check/{check_id}/code")
    def check_code(check_id: str, file: str, line: int) -> dict:
        return checks.code(checks.get(check_id), file, max(1, line))

    @app.post("/api/check/{check_id}/scan", dependencies=own)
    def check_scan(check_id: str, body: ChoiceIn) -> dict:
        check = checks.get(check_id)
        checks.rescan(check, list(dict.fromkeys(body.payouts)), body.guards, body.limit)
        return check.to_dict()

    @app.post("/api/check/{check_id}/fix", dependencies=own)
    def check_fix(check_id: str, body: FixIn) -> dict:
        check = checks.get(check_id)
        checks.repair(check, body.doors, body.checks)
        return check.to_dict()

    @app.post("/api/check/{check_id}/{action}", dependencies=own)
    def check_action(check_id: str, action: Literal["apply", "undo"]) -> dict:
        check = checks.get(check_id)
        (checks.apply if action == "apply" else checks.undo)(check)
        return check.to_dict()

    @app.get("/api/check/{check_id}/proof.zip")
    def check_proof(check_id: str) -> Response:
        return Response(checks.archive(checks.get(check_id), tests=True), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="moneypath-proof.zip"'})

    @app.get("/api/check/{check_id}/fixed.{kind}")
    def check_download(check_id: str, kind: Literal["zip", "patch"]) -> Response:
        check = checks.get(check_id)
        data = checks.archive(check) if kind == "zip" else checks.whole_patch(check).encode()
        return Response(data, media_type="application/zip" if kind == "zip" else "text/x-diff",
                        headers={"Content-Disposition": f'attachment; filename="moneypath-fix.{kind}"'})

    @app.post("/api/desk/ask")
    async def desk_ask(request: Request, x_signature: Annotated[str, Header(max_length=100)] = "") -> dict:
        """The only address here that other programs call. Each question is signed with the app's own key."""
        data = bytearray()
        async for piece in request.stream():
            data += piece
            if len(data) > 200_000:
                raise HTTPException(413, "This payment is too large to show to a person")
        return await run_in_threadpool(desk.ask, bytes(data), x_signature)

    @app.get("/api/desk")
    def desk_state() -> dict:
        return {**desk.state(), "test_shop": SHOP_NAME, "test_balance_paise": shop.balance}

    @app.post("/api/desk/people", dependencies=own)
    def desk_person(body: PersonIn) -> dict:
        desk.add_person(body.name, body.pin, body.by, body.by_pin)
        return desk_state()

    @app.post("/api/desk/apps", dependencies=own)
    def desk_app(body: AppIn) -> dict:
        return desk.add_service(body.name, body.unit, body.mode, body.by, body.by_pin)

    @app.post("/api/desk/payments/{number}", dependencies=own)
    def desk_decide(number: int, body: DecisionIn) -> dict:
        return desk.decide(number, body.name, body.pin, body.approve)

    @app.post("/api/desk/try", dependencies=own)
    async def desk_try(body: TryIn) -> dict:
        return await shop.pay(body.recipient, body.amount_paise)

    @app.get("/api/ai")
    def ai_model() -> dict:
        with httpx.Client(trust_env=False) as client:
            return {"model": model.name(client), "where": "on this computer"}

    @app.post("/api/ai/chat", dependencies=own)
    def ai_chat(body: ChatIn) -> dict:
        try:
            with httpx.Client(trust_env=False) as client:
                return model.chat(client, body.system, body.tools, [m.model_dump() for m in body.messages])
        except model.ModelError as error:
            raise HTTPException(503, str(error)) from None

    @app.get("/api/brake")
    def brake_state() -> dict:
        return {"rules": brake.describe(), "payouts": brake.list(ACCOUNT)}

    @app.post("/api/brake/payouts")
    def brake_request(body: PayoutIn,
                      idempotency_key: Annotated[str, Header(min_length=8, max_length=100)]) -> dict:
        return brake.request(ACCOUNT, idempotency_key, body.recipient, body.amount_paise, body.requested_by)

    @app.post("/api/brake/payouts/{payout_id}/review")
    def brake_review(payout_id: int, body: ReviewIn) -> dict:
        return brake.review(payout_id, body.reviewer, body.approve)

    @app.post("/api/brake/reset")
    def brake_reset() -> dict:
        brake.reset(ACCOUNT, HISTORY)
        return brake_state()

    @app.get("/api/results")
    def results() -> dict:
        path = root / "benchmark" / "results" / "results.json"
        if not path.is_file():
            raise HTTPException(404, "No benchmark results yet. Run: python benchmark/run.py")
        return json.loads(path.read_text("utf-8"))

    @app.get("/api/outside")
    def outside() -> dict:
        """Counts from projects written by other people. Their names are never stored here."""
        files = {"first": "first_outside_run.json", "today": "outside_today.json",
                 "unseen": "first_outside_second_run.json", "flask": "first_outside_flask_run.json",
                 "flask_today": "outside_flask_today.json",
                 "risks": "first_outside_risks_run.json", "risks_today": "outside_risks_today.json",
                 "tools": "first_outside_tools_run.json", "tools_today": "outside_tools_today.json"}
        folder = root / "benchmark" / "results"
        if not all((folder / name).is_file() for name in files.values()):
            raise HTTPException(404, "No outside results yet. See benchmark/README.md")
        return {key: json.loads((folder / name).read_text("utf-8")) for key, name in files.items()}

    @app.get("/api/{rest:path}", include_in_schema=False)
    def no_such_api(rest: str) -> None:
        raise HTTPException(404, "There is no such address")

    dist = (root / "web" / "dist").resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        """The built website. Unknown pages get index.html, because React handles them."""
        if not (dist / "index.html").is_file():
            return JSONResponse({"detail": "The website is not built. Run: npm run build (in web/)"}, 404)
        file = (dist / path).resolve()
        if path and file.is_file() and file.is_relative_to(dist):
            return FileResponse(file)
        return FileResponse(dist / "index.html")

    return app


def serve() -> None:
    import uvicorn
    port = int(os.environ.get("MONEYPATH_PORT", "8787"))
    print(f"Jagrith is running at http://127.0.0.1:{port}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    serve()
