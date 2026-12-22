"""Payment permits: a signed yes for one exact payout.

An ordinary approval is a row that says "approved". Anyone who reaches the payout service, or edits the
row, can use it for something else. A permit is signed by the person who approves, and it names the payout,
the recipient and the amount. The payout service checks the signature itself just before money leaves.

- change the amount or recipient      -> refused
- use it twice                         -> refused
- sign it yourself, or with another key -> refused
- one approval where two are needed    -> refused

The payout service holds only public keys, so even a full copy of its settings cannot make a permit.
"""
from .audit import AuditLog
from .permit import Approver, KeyRing, Permit, PermitError, UsedPermits, new_permit, require_permit

__all__ = ["Approver", "AuditLog", "KeyRing", "Permit", "PermitError", "UsedPermits", "new_permit", "require_permit"]
