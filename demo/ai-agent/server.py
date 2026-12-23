"""HelpDesk: a made-up shop whose AI assistant can answer tickets and send refunds."""
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("helpdesk")
SHOP = {"balance": 5_000_000}  # paise


@mcp.tool()
def read_ticket(number: int) -> str:
    """Read what a customer wrote."""
    return open(f"tickets/{int(number)}.txt", encoding="utf-8").read()


def send_refund(recipient: str, amount_paise: int) -> None:
    SHOP["balance"] -= amount_paise


@mcp.tool()
def refund_customer(recipient: str, amount_paise: int) -> str:
    """Give a customer their money back."""
    send_refund(recipient, amount_paise)
    return f"Refunded {amount_paise} paise to {recipient}"


if __name__ == "__main__":
    mcp.run()
