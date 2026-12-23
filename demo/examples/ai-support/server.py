"""Tools for the support agent. It reads tickets, so strangers can talk to it."""
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("support")
APPROVALS: dict[str, dict] = {}


def check_limit(amount: int):
    if amount > 300_000:
        raise ValueError("Refunds go up to 3,000 rupees")


def check_approval(payment_id: str, account: str, amount: int):
    record = APPROVALS.get(payment_id)
    if record is None or record["status"] != "approved":
        raise PermissionError("A person has to approve this")
    if record["account"] != account or record["amount"] != amount:
        raise PermissionError("The approval is for another payment")


def send_payout(account: str, amount: int):
    httpx.post("https://bank.example/transfers", json={"account": account, "amount": amount})


@mcp.tool()
def read_ticket(number: str) -> str:
    """Read what the customer wrote."""
    return f"Ticket {number}: my kettle arrived broken"


@mcp.tool()
def refund(payment_id: str, account: str, amount: int) -> str:
    """Refund a customer. The amount is in paise."""
    send_payout(account, amount)
    return "sent"


mcp.run()
