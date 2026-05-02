"""Settings driven by env vars (the GitHub Action wires them in)."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HEALDOCS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"
    repair_model: str = "gpt-4o"
    style_check_model: str = "gpt-4o-mini"

    repo_root: Path = Path(".")
    docs_globs: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["docs/**/*.md", "README.md"]
    )
    code_globs: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["src/**/*.py", "src/**/*.ts", "src/**/*.tsx"]
    )
    index_path: Path = Path(".healdocs/index.json")

    auto_fix_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    flag_threshold: float = Field(default=0.55, ge=0.0, le=1.0)

    github_token: str = ""
    github_repository: str = ""
    base_branch: str = "main"
    head_branch_prefix: str = "self-healing-docs/"
    pr_number: int = 0

    request_timeout_s: float = Field(default=60.0, gt=0)
    max_retries: int = Field(default=2, ge=0)
    log_level: str = "INFO"

    @field_validator("docs_globs", "code_globs", mode="before")
    @classmethod
    def _split_csv(cls, value: Any) -> Any:
        # Accept either a JSON list, a Python list, or a comma-separated string —
        # the GitHub Action passes the latter via env var, which pydantic-settings
        # would otherwise reject.
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                return value  # let pydantic parse JSON
            return [item.strip() for item in stripped.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _check_thresholds(self) -> Settings:
        if self.auto_fix_threshold < self.flag_threshold:
            raise ValueError("auto_fix_threshold must be >= flag_threshold")
        return self


def load_settings(**overrides: Any) -> Settings:
    return Settings(**overrides)
