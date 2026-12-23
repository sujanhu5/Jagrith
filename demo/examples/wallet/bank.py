import httpx

BANK = "https://bank.example/transfers"


def send_payout(account: str, amount: int, reference: str) -> dict:
    """Amounts are in paise."""
    reply = httpx.post(BANK, json={"account": account, "amount": amount, "reference": reference}, timeout=10)
    reply.raise_for_status()
    return reply.json()
