"""Loads config.toml into plain nested dictionaries."""

import tomllib
from pathlib import Path

CONFIG_FILE = Path(__file__).parent.parent / "config.toml"


def load_config(path=CONFIG_FILE):
    with open(path, "rb") as file:
        return tomllib.load(file)
