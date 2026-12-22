"""Turns results into JSON, text and Markdown. The same input gives the same bytes."""
from __future__ import annotations

import hashlib

from . import __version__, explain
from .model import GUARD_LABELS, SAFE, UNKNOWN, UNSAFE, Loc, Route
from .scan import DiffResult, Result


def _loc(loc: Loc | None) -> dict | None:
    return {"file": loc.file, "line": loc.line} if loc else None


def route_dict(route: Route) -> dict:
    return {
        "status": route.status,
        "title": explain.title(route) if route.status != SAFE else "This route has every required guard",
        "summary": explain.summary(route),
        "advice": explain.advice(route) if route.responsible else "",
        "missing_guards": list(route.missing),
        "unconfirmed_guards": list(route.unconfirmed),
        "uncertain": list(route.uncertain),
        "guard_notes": [{"guard": n.guard, "reason": n.reason, **_loc(n.loc)} for n in route.notes],
        "responsible": _loc(route.responsible),
        "approval_covers": dict(sorted(route.ties.items())),
        "steps": [{
            "node": s.node.id, "kind": s.node.kind, "label": s.node.label, "text": explain.step_text(route, i),
            "credential": s.credential, "relation": s.edge.kind if s.edge else "",
            "source": _loc(s.edge.loc) if s.edge else None,
            "guards_confirmed": sorted(s.edge.confirmed) if s.edge else [],
        } for i, s in enumerate(route.steps)],
    }


def to_dict(result: Result, with_graph: bool = True) -> dict:
    out: dict = {"tool": "moneypath", "version": __version__, "result": result.status}
    if isinstance(result, DiffResult):
        out |= {
            "result_before": result.before_status,
            "new_routes": [route_dict(r) for r in result.new_routes],
            "existing_routes": [route_dict(r) for r in result.existing_routes],
            "closed_routes": [route_dict(r) for r in result.closed_routes],
            "changed_files": result.changed_files,
            "policy_changes": result.policy_changes,
        }
    else:
        out["routes"] = [route_dict(r) for r in result.routes]
    out["protected_routes"] = [route_dict(r) for r in result.protected]
    out["weak_approvals"] = explain.weak_approvals(result.protected)
    out["issues"] = [{"message": message, **_loc(loc)} for message, loc in result.issues]
    out["info"] = sorted(result.graph.info)
    if with_graph:
        nodes, edges = result.graph.nodes, result.graph.edges
        out["graph"] = {
            "nodes": [{"id": n.id, "kind": n.kind, "label": n.label, "service": result.graph.service_of.get(n.id, "")}
                      for n in nodes.values()],
            "edges": [{"from": e.src, "to": e.dst, "relation": e.kind, "label": e.label, **_loc(e.loc),
                       "guards_confirmed": sorted(e.confirmed), "guards_unconfirmed": sorted(e.maybe),
                       "certain": e.certain} for e in edges],
        }
    return out


HEADLINE = {
    SAFE: "SAFE: every route to a payout has authentication, an amount limit and approval.",
    UNSAFE: "UNSAFE: money can leave without the required guards.",
    UNKNOWN: "UNKNOWN: MoneyPath could not confirm that every route is protected, so the check fails.",
}


def _route_text(route: dict) -> list[str]:
    lines = [f"[{route['status']}] {route['title']}"]
    for number, step in enumerate(route["steps"], 1):
        where = f"  ({step['source']['file']}:{step['source']['line']})" if step["source"] else ""
        lines.append(f"  {number}. {step['text']}{where}")
    lines.append(f"  Why: {route['summary']}")
    if route["responsible"]:
        lines.append(f"  Look at: {route['responsible']['file']}:{route['responsible']['line']}")
    lines.append(f"  Fix: {route['advice']}")
    if "ai_explanation" in route:
        lines.append(f"  AI wording (does not affect the result): {route['ai_explanation']}")
    return lines + [""]


def to_text(report: dict) -> str:
    lines = [HEADLINE[report["result"]], ""]
    if "new_routes" in report:
        for heading, key in (("New routes created by this change", "new_routes"),
                             ("Routes that already existed", "existing_routes")):
            lines.append(f"{heading}: {len(report[key])}")
            for route in report[key]:
                lines += _route_text(route)
        lines.append(f"Routes closed by this change: {len(report['closed_routes'])}")
        lines += [f"Policy change: {text}" for text in report["policy_changes"]]
    else:
        for route in report["routes"]:
            lines += _route_text(route)
    for issue in report["issues"]:
        lines.append(f"Could not check: {issue['message']} ({issue['file']}:{issue['line']})")
    lines += [f"Note: {text}" for text in report["info"]]
    lines.append(f"Protected routes to money: {len(report['protected_routes'])}")
    lines += [f"Weak approval: {text}" for text in report["weak_approvals"]]
    if fix := report.get("fix"):
        lines += ["", f"Suggested fix ({'verified by a new scan' if fix['verified'] else 'NOT verified'}): "
                      f"{fix['description']}", fix["patch"].rstrip()]
    return "\n".join(lines).rstrip() + "\n"


def _cell(text: str) -> str:
    """Names come from the project being checked, so keep them from acting as Markdown."""
    for char in "\\`*_{}[]<>|#!":
        text = text.replace(char, "\\" + char)
    return text.replace("\n", " ").replace("@", "@\u200b")


def to_markdown(report: dict) -> str:
    out = ["## MoneyPath", "", f"**{HEADLINE[report['result']]}**", ""]
    groups = [("New routes created by this change", report.get("new_routes", [])),
              ("Routes that already existed", report.get("existing_routes", [])),
              ("Routes", report.get("routes", []))]
    for heading, routes in groups:
        if not routes:
            continue
        out += [f"### {heading}", ""]
        for route in routes:
            out += [f"**{route['status']}** {_cell(route['title'])}", "", "| Step | What happens | Source |",
                    "| --- | --- | --- |"]
            for number, step in enumerate(route["steps"], 1):
                where = f"{step['source']['file']}:{step['source']['line']}" if step["source"] else ""
                out.append(f"| {number} | {_cell(step['text'])} | {_cell(where)} |")
            out += ["", _cell(route["summary"]), "", _cell(route["advice"]), ""]
    for text in report.get("policy_changes", []):
        out.append(f"- Policy change: {_cell(text)}")
    out += [f"- Weak approval: {_cell(text)}" for text in report["weak_approvals"]]
    for issue in report["issues"]:
        out.append(f"- Could not check: {_cell(issue['message'])} ({_cell(issue['file'])}:{issue['line']})")
    return "\n".join(out).rstrip() + "\n"


RULES = {
    UNSAFE: ("unsafe-route", "Money can leave without the required guards", "error"),
    UNKNOWN: ("unknown-route", "A route to a payout could not be confirmed", "error"),
    "WEAK": ("weak-approval", "An approval is not proven to be about the payout that is sent", "warning"),
    "ISSUE": ("could-not-check", "Part of the project could not be checked", "error"),
}


def to_sarif(report: dict) -> dict:
    """SARIF 2.1.0, the format that GitHub code scanning and other security tools read."""
    def place(source: dict, text: str = "") -> dict:
        out: dict = {"physicalLocation": {"artifactLocation": {"uri": source["file"]},
                                          "region": {"startLine": max(1, source["line"])}}}
        return out | ({"message": {"text": text}} if text else {})

    results = []
    for key, state in (("new_routes", "new"), ("existing_routes", "unchanged"), ("routes", None)):
        for route in report.get(key, []):
            steps = [{"location": place(s["source"], s["text"])} for s in route["steps"] if s["source"]]
            identity = "|".join([route["status"], *(s["node"] for s in route["steps"]), *route["missing_guards"]])
            results.append({
                "ruleId": RULES[route["status"]][0], "level": "error",
                "message": {"text": f"{route['title']}. {route['summary']} {route['advice']}"},
                "locations": [place(route["responsible"])],
                "codeFlows": [{"threadFlows": [{"locations": steps}]}],
                "partialFingerprints": {"route/v1": hashlib.sha256(identity.encode()).hexdigest()[:32]},
            } | ({"baselineState": state} if state else {}))
    if report["result"] == UNKNOWN:
        for text in report["weak_approvals"]:  # reported as errors only in strict mode
            file, _, line = text.rsplit("(", 1)[1].rstrip(").").rpartition(":")
            results.append({"ruleId": "weak-approval", "level": "warning", "message": {"text": text},
                            "locations": [place({"file": file, "line": int(line)})]})
    for issue in report["issues"]:
        results.append({"ruleId": RULES["ISSUE"][0], "level": "error", "message": {"text": issue["message"]},
                        "locations": [place(issue)]})
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "MoneyPath", "semanticVersion": __version__, "rules": [
                {"id": name, "shortDescription": {"text": text}, "defaultConfiguration": {"level": level}}
                for name, text, level in RULES.values()]}},
            "results": results,
        }],
    }
