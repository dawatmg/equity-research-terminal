"""Runtime configuration for the data layer.

The one non-negotiable field is ``user_agent``. SEC rejects requests
without a descriptive User-Agent carrying a real name and email, so there
is deliberately **no default** — a placeholder would either get us blocked
or misrepresent who is hitting their servers. It must be supplied.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

# Resolution order for the User-Agent, most explicit first.
ENV_USER_AGENT = "EDGARVAL_USER_AGENT"
LOCAL_CONFIG = "edgarval.config.json"


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    user_agent: str                       # REQUIRED — "Name <email>"
    cache_dir: Path = Path(".edgar_cache")
    rate_limit_per_sec: float = 8.0       # SEC allows 10/s; stay under it
    prefer: str = "as_reported"           # "as_reported" | "restated"
    request_timeout: float = 30.0
    max_retries: int = 5
    use_cache: bool = True

    def __post_init__(self) -> None:
        if not self.user_agent or "@" not in self.user_agent:
            raise ConfigError(
                "A User-Agent containing a real name and email is mandatory "
                "(SEC rejects requests without one). Pass --user-agent, set "
                f"${ENV_USER_AGENT}, or add \"user_agent\" to {LOCAL_CONFIG}."
            )
        self.cache_dir = Path(self.cache_dir)
        if self.prefer not in ("as_reported", "restated"):
            raise ConfigError(f"prefer must be 'as_reported' or 'restated', got {self.prefer!r}")


def resolve_user_agent(cli_value: str | None = None, cwd: Path | None = None) -> str:
    """Find the User-Agent from (in order): CLI flag, env var, local config
    file. Raises ConfigError if none is set — never invents one."""
    if cli_value:
        return cli_value
    env = os.environ.get(ENV_USER_AGENT)
    if env:
        return env
    path = (cwd or Path.cwd()) / LOCAL_CONFIG
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        ua = data.get("user_agent")
        if ua:
            return ua
    raise ConfigError(
        f"No User-Agent found. Pass --user-agent \"Name <email>\", set "
        f"${ENV_USER_AGENT}, or create {LOCAL_CONFIG} with a \"user_agent\" key."
    )
