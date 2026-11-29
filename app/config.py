"""Runtime settings, read from environment variables."""

from __future__ import annotations

import logging
import os
import secrets
import tempfile
from dataclasses import dataclass, field

log = logging.getLogger("supplier_desk")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    db_path: str = field(default_factory=lambda: os.path.join(tempfile.gettempdir(), "supplier_desk.sqlite"))
    napster_api_key: str = ""
    napster_base_url: str = "https://companion-api.napster.com"
    public_url: str = ""
    fn_key_supplier: str = ""
    fn_key_cfo: str = ""
    supplier_agent_id: str = ""
    cfo_agent_id: str = ""
    supplier_photo_url: str = ""
    cfo_photo_url: str = ""
    admin_key: str = ""

    def __post_init__(self) -> None:
        # Without configured keys the tool URLs get random per-process secrets,
        # so they are unreachable rather than guessable.
        if not self.fn_key_supplier:
            self.fn_key_supplier = secrets.token_urlsafe(18)
            log.warning("FN_KEY_SUPPLIER not set; using a random key for this process")
        if not self.fn_key_cfo:
            self.fn_key_cfo = secrets.token_urlsafe(18)
            log.warning("FN_KEY_CFO not set; using a random key for this process")
        if self.fn_key_supplier == self.fn_key_cfo:
            raise ValueError("FN_KEY_SUPPLIER and FN_KEY_CFO must differ")

    @classmethod
    def from_env(cls) -> "Settings":
        kwargs = dict(
            napster_api_key=_env("NAPSTER_API_KEY"),
            napster_base_url=_env("NAPSTER_BASE_URL", "https://companion-api.napster.com").rstrip("/"),
            public_url=_env("PUBLIC_URL").rstrip("/"),
            fn_key_supplier=_env("FN_KEY_SUPPLIER"),
            fn_key_cfo=_env("FN_KEY_CFO"),
            supplier_agent_id=_env("SUPPLIER_AGENT_ID"),
            cfo_agent_id=_env("CFO_AGENT_ID"),
            supplier_photo_url=_env("SUPPLIER_PHOTO_URL"),
            cfo_photo_url=_env("CFO_PHOTO_URL"),
            admin_key=_env("ADMIN_KEY"),
        )
        if _env("DB_PATH"):
            kwargs["db_path"] = _env("DB_PATH")
        return cls(**kwargs)

    def role_for_key(self, key: str) -> str | None:
        """Map a secret URL path key to a tool role. The model never controls this."""
        if secrets.compare_digest(key, self.fn_key_supplier):
            return "supplier"
        if secrets.compare_digest(key, self.fn_key_cfo):
            return "cfo"
        return None

    def agent_configured(self, role: str) -> bool:
        agent_id = self.supplier_agent_id if role == "supplier" else self.cfo_agent_id
        return bool(self.napster_api_key and agent_id)
