"""FastAPI app. Listens on this computer only and uses fake data only."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.middleware.trustedhost import TrustedHostMiddleware

from moneypath import __version__
from moneypath.model import ToolError

from .brake import MAX_PAISE, Brake, BrakeError
from . import permits
from .demo import SYSTEMS, Demo, DemoError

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


class ReviewIn(Strict):
    reviewer: Name
    approve: StrictBool


def create_app(root: Path = ROOT, db_path: Path | None = None, brake: Brake | None = None) -> FastAPI:
    app = FastAPI(title="MoneyPath API", version=__version__)
    # Stops other websites from reaching this local API through a misleading host name.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    demos = {name: Demo(root / "demo", name) for name in SYSTEMS}
    brake = brake or Brake(db_path or Path(os.environ.get("MONEYPATH_DB") or root / "data" / "brake.db"))
    if not brake.list(ACCOUNT, 1):
        brake.reset(ACCOUNT, HISTORY)

    @app.exception_handler(ToolError)
    def tool_error(_: Request, error: ToolError) -> JSONResponse:
        return JSONResponse({"detail": f"The scan could not run: {error}"}, 500)

    @app.exception_handler(DemoError)
    def demo_error(_: Request, error: DemoError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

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
                 "unseen": "first_outside_second_run.json"}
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
    print(f"MoneyPath is running at http://127.0.0.1:{port}")
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    serve()
