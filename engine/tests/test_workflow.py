"""The GitHub check must stay read-only, secret-free and unable to run pull request code."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FILES = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
CHECK = yaml.safe_load((ROOT / ".github/workflows/moneypath.yml").read_text("utf-8"))
ACTION = yaml.safe_load((ROOT / "action.yml").read_text("utf-8"))
STEPS = ACTION["runs"]["steps"]


@pytest.mark.parametrize("path", [*FILES, ROOT / "action.yml"], ids=lambda p: p.name)
def test_everything_it_uses_is_pinned_and_keeps_no_password(path):
    text = path.read_text("utf-8")
    uses = [u for u in re.findall(r"uses: (\S+)", text) if u != "./base"]
    assert uses and all(re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", u) for u in uses)
    assert text.count("persist-credentials: false") == text.count("actions/checkout@")
    assert "secrets." not in text


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_workflows_can_only_read(path):
    data = yaml.safe_load(path.read_text("utf-8"))
    assert data["permissions"] == {"contents": "read"} and "pull_request_target" not in data[True]


def test_the_tool_comes_from_the_base_branch():
    steps = CHECK["jobs"]["money"]["steps"]
    assert steps[0]["with"]["ref"] == "${{ github.event.pull_request.base.sha }}" and steps[0]["with"]["path"] == "base"
    assert steps[1]["uses"] == "./base"


def test_the_action_never_runs_from_a_folder_with_pull_request_files():
    for step in STEPS:
        if "run" in step:
            assert "${{" not in step["run"], "event data must not be pasted into a shell script"
            if any(word in step["run"] for word in ("python", "moneypath-review", "gh ")):
                assert step["working-directory"] == "${{ runner.temp }}"
            assert "python" not in step["run"] or "python -I" in step["run"]


def _bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    # On Windows a bare "bash" may be WSL, which cannot see these paths. Use the one that comes with Git.
    git = shutil.which("git")
    options = [folder / "bin" / "bash.exe" for folder in Path(git).parents] if git else []
    return next((str(o) for o in options if o.exists()), None)


def _step(name: str, folder: Path, **env: str) -> subprocess.CompletedProcess:
    bash = _bash()
    if not bash:
        pytest.skip("bash is not installed")
    step = next(s["run"] for s in STEPS if s.get("name") == name)
    scripts = str(Path(sys.executable).parent)
    full = {**os.environ, "GITHUB_STEP_SUMMARY": "summary.md", "GITHUB_OUTPUT": "output.txt",
            "PATH": scripts + os.pathsep + os.environ["PATH"], **env}
    return subprocess.run([bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", step], cwd=folder, env=full,
                          capture_output=True, text=True, encoding="utf-8")


@pytest.mark.parametrize("before,after,code,text", [
    ("pull-request/before", "pull-request/harmless", 0, "opens no new way"),
    ("pull-request/before", "pull-request/risky", 1, "POST /refund/quick"),
    ("paynest-safe", "paynest-unsafe", 1, "docker-compose.yml, line 31"),
    ("", "pull-request/before", 0, "opens no new way"),  # a project that is new in this change
])
def test_review_step_really_runs(tmp_path, before, after, code, text):
    for side, name in (("before", before), ("after", after)):
        if name:
            shutil.copytree(ROOT / "demo" / name, tmp_path / side / "app/p")
    done = _step("Review", tmp_path, VERSIONS=tmp_path.as_posix(), PROJECT_PATH="app/p", FAIL_ON="new", LIMIT="5000000")
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "output.txt").read_text("utf-8").strip() == f"code={code}"
    assert text in (tmp_path / "summary.md").read_text("utf-8")
    assert ("::error file=app/p/" in done.stdout) is (code == 1)
    assert _step("Result", tmp_path, CODE=str(code)).returncode == code


def test_a_tool_error_fails_the_check(tmp_path):
    done = _step("Review", tmp_path, VERSIONS=tmp_path.as_posix(), PROJECT_PATH=".", FAIL_ON="new", LIMIT="0")
    assert done.returncode == 0 and "code=2" in (tmp_path / "output.txt").read_text("utf-8")
    assert "could not run" in (tmp_path / "summary.md").read_text("utf-8")
    assert _step("Result", tmp_path, CODE="").returncode == 2  # no answer is never a pass


@pytest.mark.parametrize("old,call", [("", "--method POST repos/a/b/issues/7/comments"), ("99", "--method PATCH repos/a/b/issues/comments/99")])
def test_comment_step_keeps_one_comment(tmp_path, old, call):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "gh").write_text(f'#!/bin/sh\necho "$@" >> calls.txt\ncase "$*" in *--jq*) echo "{old}";; esac\n', "utf-8", newline="\n")
    (fake / "gh").chmod(0o755)
    (tmp_path / "moneypath.md").write_text("x", "utf-8")
    done = _step("Comment", tmp_path, REPOSITORY="a/b", NUMBER="7", GH_TOKEN="t", PATH=str(fake) + os.pathsep + os.environ["PATH"])
    assert done.returncode == 0, done.stderr
    assert call in (tmp_path / "calls.txt").read_text("utf-8").splitlines()[-1]
