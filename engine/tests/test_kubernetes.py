import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import GUARDS, HEADER, PAY, POLICY, write  # noqa: E402

from moneypath import cli  # noqa: E402
from moneypath.scan import scan  # noqa: E402


def pod(name, env="", ns="pay", tail=""):
    return f"""
apiVersion: apps/v1
kind: Deployment
metadata: {{name: {name}, namespace: {ns}}}
spec:
  template:
    metadata: {{labels: {{app: {name}}}}}
    spec:
      containers:
        - name: main
          image: registry.example/{name}:1
          env: [{env}]
{tail}---
"""


def svc(name, kind="ClusterIP", ns="pay", more=""):
    return f"""
apiVersion: v1
kind: Service
metadata: {{name: {name}, namespace: {ns}{more}}}
spec:
  type: {kind}
  selector: {{app: {name}}}
---
"""


KEY = "{name: KEY, valueFrom: {secretKeyRef: {name: payout, key: live}}}"
BASE = pod("front", "{name: BANK, value: 'http://bank.pay.svc.cluster.local:80'}, " + KEY) + svc("front", "LoadBalancer") + \
    pod("bank", KEY) + svc("bank")
FRONT = HEADER.replace('LIMIT = int(os.environ["LIMIT"])', "LIMIT = 1").replace("def send_money(amount): pass", "") + \
    '\n@app.post("/go")\ndef go(amount: int):\n    httpx.post(f"{os.environ[\'BANK\']}/send")\n'
BANK = HEADER.replace('LIMIT = int(os.environ["LIMIT"])', "") + """
def require_key(x_key: str = Header("")):
    if not hmac.compare_digest(x_key, os.environ["KEY"]):
        raise HTTPException(401)
@app.post("/send", dependencies=[Depends(require_key)])
def send(amount: int):
    send_money(amount)
"""


def cluster(root, manifests, **files):
    return write(root, {"moneypath.yaml": POLICY + "services:\n  front: {code: front}\n  bank: {code: bank}\n",
                        "k8s/all.yaml": manifests, "front/main.py": FRONT, "bank/main.py": BANK, **files})


def policy(allow):
    return f"""
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: {{name: bank, namespace: pay}}
spec:
  podSelector: {{matchLabels: {{app: bank}}}}
  ingress: {allow}
---
"""


@pytest.mark.parametrize("name,manifests,status", [
    ("open", BASE, "UNSAFE"),
    ("other key", BASE.replace("{name: payout, key: live}", "{name: payout, key: test}", 1), "SAFE"),
    ("not public", BASE.replace("LoadBalancer", "ClusterIP"), "SAFE"),
    ("internal balancer", BASE.replace("name: front, namespace: pay}\nspec:\n  type", 'name: front, namespace: pay, annotations: {"service.beta.kubernetes.io/aws-load-balancer-internal": "true"}}\nspec:\n  type'), "SAFE"),
    ("node port", BASE.replace("LoadBalancer", "NodePort"), "UNSAFE"),
    ("nobody allowed", BASE + policy("[]"), "SAFE"),
    ("front allowed", BASE + policy("[{from: [{podSelector: {matchLabels: {app: front}}}]}]"), "UNSAFE"),
    ("other allowed", BASE + policy("[{from: [{podSelector: {matchLabels: {app: gateway}}}]}]"), "SAFE"),
    ("everyone allowed", BASE + policy("[{}]"), "UNSAFE"),
    ("whole namespace", BASE + policy("[{from: [{namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: pay}}}]}]"), "UNSAFE"),
    ("complex selector", BASE + policy("[{from: [{podSelector: {matchExpressions: [{key: app, operator: Exists}]}}]}]"), "UNKNOWN"),
    ("gateway api", BASE.replace("LoadBalancer", "ClusterIP") + "apiVersion: x\nkind: HTTPRoute\nmetadata: {name: r}\n", "UNKNOWN"),
])
def test_who_can_reach_the_bank(tmp_path, name, manifests, status):
    result = scan(cluster(tmp_path, manifests))
    assert result.status == status, [r.uncertain for r in result.routes]


def test_ingress_and_config_map(tmp_path):
    text = BASE.replace("LoadBalancer", "ClusterIP").replace(
        "{name: BANK, value: 'http://bank.pay.svc.cluster.local:80'}", "{name: BANK, valueFrom: {configMapKeyRef: {name: urls, key: bank}}}") + """
apiVersion: v1
kind: ConfigMap
metadata: {name: urls, namespace: pay}
data:
  bank: http://bank
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: web, namespace: pay}
spec:
  rules:
    - http:
        paths:
          - path: /
            backend:
              service:
                name: front
"""
    result = scan(cluster(tmp_path, text))
    assert result.status == "UNSAFE"
    lines = (tmp_path / "k8s/all.yaml").read_text().splitlines()
    assert lines[result.routes[0].responsible.line - 1].strip() == "bank: http://bank"
    assert lines[result.routes[0].edges[0].loc.line - 1].strip() == "name: front"


@pytest.mark.parametrize("files", [{"chart/Chart.yaml": "name: x\n"}, {"k8s/t.yaml": "apiVersion: v1\nkind: {{ .x }}\n"},
                                   {"k8s/kustomization.yaml": "apiVersion: k\nkind: Kustomization\npatches: []\n"}])
def test_templates_are_not_guessed(tmp_path, files):
    assert scan(cluster(tmp_path, BASE.replace("LoadBalancer", "ClusterIP"), **files)).status == "UNKNOWN"


def test_code_that_cannot_be_found_is_unknown(tmp_path):
    root = cluster(tmp_path, BASE)
    (root / "moneypath.yaml").write_text(POLICY + "services:\n  bank: {code: bank}\n")
    assert scan(root).status == "UNKNOWN"


def test_permit_library_counts_as_a_tied_approval(tmp_path):
    from helpers import shop
    code = GUARDS + "from moneypath_permit import require_permit\n" + PAY.replace(
        "def pay(payout_id: str,", "def pay(payout_id: str, token: str,").replace(
        "require_approval(payout_id)", "require_permit(token, payout_id=payout_id, recipient='x', amount_paise=amount, keys=1, used=2)")
    result = scan(shop(tmp_path / "a", code))
    assert result.status == "SAFE" and result.protected[0].ties["amount"] == "tied"
    wrong = scan(shop(tmp_path / "b", code.replace("amount_paise=amount", "amount_paise=100")))
    assert wrong.status == "UNSAFE"


def test_sarif(capsys):
    demo = Path(__file__).resolve().parents[2] / "demo"
    assert cli.main(["diff", str(demo / "paynest-safe"), str(demo / "paynest-unsafe"), "--format", "sarif"]) == 1
    data = json.loads(capsys.readouterr().out)
    found = data["runs"][0]["results"][0]
    assert data["version"] == "2.1.0" and found["baselineState"] == "new"
    place = found["locations"][0]["physicalLocation"]
    assert (place["artifactLocation"]["uri"], place["region"]["startLine"]) == ("docker-compose.yml", 31)
    assert len(found["codeFlows"][0]["threadFlows"][0]["locations"]) == 4


def test_same_secret_in_another_namespace_is_the_same_key(tmp_path):
    """Found by round 2: a copied secret in a second namespace must not look like a different key."""
    text = pod("front", "{name: BANK, value: 'http://bank.pay'}, " + KEY, ns="web") + svc("front", "LoadBalancer", ns="web") + \
        pod("bank", KEY) + svc("bank")
    assert scan(cluster(tmp_path, text)).status == "UNSAFE"


def test_strict_approvals(capsys):
    base = str(Path(__file__).resolve().parents[2] / "benchmark/bases/minipay")
    assert cli.main(["scan", base]) == 0
    assert "Weak approval" in capsys.readouterr().out
    assert cli.main(["scan", base, "--strict-approvals", "--format", "sarif"]) == 1
    found = json.loads(capsys.readouterr().out)["runs"][0]["results"]
    assert {f["ruleId"] for f in found} == {"weak-approval"}
    cloud = str(Path(__file__).resolve().parents[2] / "demo/paynest-cloud")
    assert cli.main(["scan", cloud, "--strict-approvals"]) == 0
