from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SignerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SIGNER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8600
    log_level: str = "INFO"

    auth_mode: Literal["token"] = "token"
    auth_token: str = "change-me"

    rate_limit_per_minute: int = Field(default=120, ge=1)

    private_key_ciphertext: str = ""
    key_provider: Literal["local", "kms", "vault"] = "local"
    key_decrypt_context: str | None = None

    audit_log_path: Path = Path("logs/signer_audit.log")

    signer_name: str = "order-signer"

