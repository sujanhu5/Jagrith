"""What the config readers produce: services, their settings and who can reach them."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .model import Loc


@dataclass(frozen=True)
class Setting:
    """One environment variable or secret, as a service receives it."""

    value: str | None  # None: the value is decided outside the project
    loc: Loc
    source: str  # the outside name, e.g. LIVE_PAYOUT_KEY

    @property
    def identity(self) -> str:
        """Two settings with the same identity are the same credential.

        Known values are compared by hash so that secrets are never printed.
        """
        if self.value is None:
            return f"name:{self.source}"
        return "value:" + hashlib.sha256(self.value.encode()).hexdigest()[:12]


@dataclass
class Exposure:
    loc: Loc
    certain: bool = True
    why: str = ""


@dataclass
class Service:
    name: str
    loc: Loc
    code: str | None = None
    image: str = ""
    env: dict[str, Setting] = field(default_factory=dict)
    env_incomplete: str = ""
    secrets: dict[str, Setting] = field(default_factory=dict)
    networks: set[str] = field(default_factory=set)
    aliases: set[str] = field(default_factory=set)
    exposures: list[Exposure] = field(default_factory=list)
    # Terraform: services (or "*") whose traffic the firewall lets in.
    allowed_from: set[str] = field(default_factory=set)
    firewall_unknown: bool = False
