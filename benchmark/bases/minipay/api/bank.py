from store import HISTORY


def send_money(recipient: str, amount_paise: int) -> str:
    """Fake bank: money leaves here."""
    HISTORY.append((recipient, amount_paise))
    return "sent"
