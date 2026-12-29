"""Loads config.toml, the briefing and the secrets."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONFIG_FILE = ROOT / "config.toml"
BRIEFING_FILE = ROOT / "prompts" / "shop_owner.md"
SECRETS_FILE = ROOT / ".env"


def load_config(path=CONFIG_FILE):
    with open(path, "rb") as file:
        return tomllib.load(file)


def load_briefing(config, path=BRIEFING_FILE):
    """Fill each [[section.name]] from the config, so the two can never disagree."""

    def look_up(match):
        value = config
        for key in match[1].split("."):
            value = value[int(key)] if key.isdigit() else value[key]
        return str(value)

    return re.sub(r"\[\[([\w.]+)\]\]", look_up, Path(path).read_text(encoding="utf-8"))


def load_secrets(path=SECRETS_FILE):
    """Read .env into a dictionary. They are never put in this program's own environment,
    so no other program it starts can pick them up by accident."""
    path = Path(path)
    if not path.exists():
        return {}
    if path.stat().st_mode & 0o077:
        raise PermissionError(f"Other users can read {path}. Run: chmod 600 {path}")
    secrets = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, equals, value = line.partition("=")
        if equals and not line.lstrip().startswith("#") and value.strip():
            secrets[name.strip()] = value.strip().strip("\"'")
    return secrets
