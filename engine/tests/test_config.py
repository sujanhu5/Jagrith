"""Reading Compose and Terraform."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from helpers import COMPOSE, POLICY, check, shop, write  # noqa: E402

from moneypath import compose, terraform  # noqa: E402
from moneypath.model import ToolError  # noqa: E402
from moneypath.project import Project  # noqa: E402
from moneypath.scan import scan  # noqa: E402

OPEN = '\n@app.post("/pay")\ndef pay(amount: int):\n    send_money(amount)\n'


@pytest.mark.parametrize("port,status", [
    ('"8000:8000"', "UNSAFE"), ('"127.0.0.1:8000:8000"', "SAFE"), ('"[::1]:8000:8000"', "SAFE"),
    ('"0.0.0.0:8000:8000"', "UNSAFE"), ('"${BIND:-127.0.0.1}:8000:8000"', "SAFE"),
    ('"${BIND}:8000:8000"', "UNKNOWN"), ('{target: 8000, published: 8000}', "UNSAFE"),
    ('{target: 8000, published: 8000, host_ip: 127.0.0.1}', "SAFE"),
])
def test_ports(tmp_path, port, status):
    result = check(tmp_path, OPEN, compose=COMPOSE.replace('"8000:8000"', port))
    assert result.status == status


def test_override_file_is_included(tmp_path):
    root = shop(tmp_path, OPEN, compose=COMPOSE.replace('    ports: ["8000:8000"]\n', ""))
    assert scan(root).status == "SAFE"
    write(root, {"docker-compose.override.yml": "services:\n  shop:\n    ports: ['8000:8000']\n"})
    result = scan(root)
    assert result.status == "UNSAFE"
    assert str(result.routes[0].edges[0].loc) == "docker-compose.override.yml:3"


def test_anchors_env_files_and_dotenv(tmp_path):
    write(tmp_path, {
        ".env": "NAME=from-dotenv\n", "extra.env": "FILE_VALUE='x y'\n", "a/Dockerfile": "FROM x\nENV BAKED=1\n",
        "docker-compose.yml": """
            x-env: &env
              SHARED: ${NAME}
            services:
              a:
                build: {context: ./a}
                env_file: extra.env
                environment:
                  <<: *env
                  OUT: ${MISSING}
              b:
                image: thing
                environment: ["SHARED=from-dotenv", "PASSED"]
            """})
    services, issues = compose.load(Project(tmp_path))
    env = {k: v.value for k, v in services["a"].env.items()}
    assert env == {"BAKED": "1", "FILE_VALUE": "x y", "SHARED": "from-dotenv", "OUT": None}
    assert services["a"].env["SHARED"].identity == services["b"].env["SHARED"].identity
    assert services["b"].env["PASSED"].value is None and not issues


@pytest.mark.parametrize("extra", ["include: [other.yml]\n", "  more:\n    extends: {service: shop}\n"])
def test_unsupported_compose_features_are_not_safe(tmp_path, extra):
    safe = COMPOSE.replace("8000:8000", "127.0.0.1:8000:8000")
    text = extra + safe if extra.startswith("include") else safe + extra
    assert check(tmp_path, OPEN, compose=text).status == "UNKNOWN"


@pytest.mark.parametrize("files,message", [
    ({}, "moneypath.yaml was not found"),
    ({"moneypath.yaml": "version: 2"}, "version must be 1"),
    ({"moneypath.yaml": POLICY.replace("5000000", "1.5")}, "whole number"),
    ({"moneypath.yaml": POLICY + "typo: 1\n"}, "unknown setting typo"),
    ({"moneypath.yaml": POLICY}, "no services were found"),
    ({"moneypath.yaml": POLICY, "docker-compose.yml": "a: [b"}, "not valid YAML"),
])
def test_tool_errors(tmp_path, files, message):
    write(tmp_path, files)
    with pytest.raises(ToolError, match=message):
        scan(tmp_path)


TF = """
variable "office" { default = "203.0.113.0/24" }
locals {
  everyone = ["0.0.0.0/0"]  # comment
}
resource "aws_security_group" "shop" {
  ingress {
    from_port   = 443
    to_port     = 443
    cidr_blocks = CIDR
  }
}
resource "aws_lambda_function" "shop" {
  function_name = "shop"
  vpc_config { security_group_ids = [aws_security_group.shop.id] }
  environment {
    variables = { LIMIT = "5000000", KEY = var.live_key }
  }
}
variable "live_key" {}
"""


@pytest.mark.parametrize("cidr,status", [
    ('["10.0.0.0/8"]', "SAFE"), ('["0.0.0.0/0"]', "UNSAFE"), ("local.everyone", "UNSAFE"),
    ("[var.office]", "UNSAFE"), ("var.somewhere", "UNKNOWN"), ('cond ? ["10.0.0.0/8"] : []', "UNKNOWN"),
])
def test_terraform_firewall(tmp_path, cidr, status):
    root = shop(tmp_path, OPEN, policy=POLICY + "services: {shop: {code: shop}}\n")
    (root / "docker-compose.yml").unlink()
    write(root, {"infra/main.tf": TF.replace("CIDR", cidr)})
    result = scan(root)
    assert result.status == status
    if status == "UNSAFE":
        assert str(result.routes[0].edges[0].loc) == "infra/main.tf:10"


def test_terraform_details(tmp_path):
    write(tmp_path, {"main.tf": TF.replace("CIDR", "[]") + """
resource "aws_lambda_function_url" "open" {
  function_name      = aws_lambda_function.shop.function_name
  authorization_type = "NONE"
}
resource "aws_lb" "front" {}
resource "random_id" "x" {}
"""})
    services, issues, info = terraform.load(Project(tmp_path))
    assert services["shop"].exposures[0].loc.line == 24
    assert services["shop"].env["KEY"].source == "var.live_key" and services["shop"].env["KEY"].value is None
    assert "aws_lb" in next(iter(issues))[0] and "random_id" in next(iter(info))


def test_bad_terraform_is_a_tool_error(tmp_path):
    write(tmp_path, {"moneypath.yaml": POLICY, "main.tf": 'resource "a" "b" {\n  x = \n'})
    with pytest.raises(ToolError):
        scan(tmp_path)


def test_links_out_of_the_project_are_not_followed(tmp_path):
    root = shop(tmp_path / "p", OPEN)
    (tmp_path / "secret.env").write_text("A=1")
    with pytest.raises(ToolError):
        Project(root).read("../secret.env")
