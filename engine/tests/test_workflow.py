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


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_workflows_are_locked_down(path):
    text = path.read_text("utf-8")
    data = yaml.safe_load(text)
    assert data["permissions"] == {"contents": "read"}
    assert "secrets." not in text and "pull_request_target" not in data[True]
    uses = re.findall(r"uses: (\S+)", text)
    assert uses and all(re.fullmatch(r"actions/[\w-]+@[0-9a-f]{40}", u) for u in uses)
    assert text.count("persist-credentials: false") == text.count("actions/checkout@")


def test_tool_comes_from_the_base_branch_and_change_is_only_read():
    runs = [s["run"] for s in CHECK["jobs"]["routes"]["steps"] if "run" in s]
    assert runs[0] == "python -m pip install ./base"
    assert sum("change" in r for r in runs) == 1
    assert "${{" not in "".join(runs), "event data must not be pasted into a shell script"


def _bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    # On Windows a bare "bash" may be WSL, which cannot see these paths. Use the one that comes with Git.
    git = shutil.which("git")
    options = [folder / "bin" / "bash.exe" for folder in Path(git).parents] if git else []
    return next((str(o) for o in options if o.exists()), None)


@pytest.mark.parametrize("after,code,text", [
    ("paynest-safe", 0, "SAFE: every route"), ("paynest-unsafe", 1, "docker-compose.yml:31"), ("missing", 2, "could not run")])
def test_compare_step_really_runs(tmp_path, after, code, text):
    bash = _bash()
    if not bash:
        pytest.skip("bash is not installed")
    shutil.copytree(ROOT / "demo/paynest-safe", tmp_path / "base/p")
    if after != "missing":
        shutil.copytree(ROOT / "demo" / after, tmp_path / "change/p")
    scripts = str(Path(sys.executable).parent)
    env = {**os.environ, "PROJECT_PATH": "p", "GITHUB_STEP_SUMMARY": "summary.md",
           "PATH": scripts + os.pathsep + os.environ["PATH"]}
    step = next(s["run"] for s in CHECK["jobs"]["routes"]["steps"] if s.get("name") == "Compare")
    done = subprocess.run([bash, "-e", "-c", step], cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == code, done.stderr
    assert text in (tmp_path / "summary.md").read_text("utf-8")
