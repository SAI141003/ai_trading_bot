import json
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_ROOT / "config.json"


def load_config():
    if not CONFIG_PATH.is_file():
        raise FileNotFoundError(f"Configuration file not found: {CONFIG_PATH}")

    with CONFIG_PATH.open(encoding="utf-8-sig") as config_file:
        config = json.load(config_file)

    if not isinstance(config, dict):
        raise ValueError("config.json must contain a JSON object")
    if "access_token" in config:
        raise ValueError(
            "Remove access_token from config.json and use DHAN_ACCESS_TOKEN instead"
        )

    config.setdefault("dry_run", True)
    config.setdefault("live_trading_enabled", False)
    config.setdefault("underlying", "NIFTY")

    if type(config["dry_run"]) is not bool:
        raise ValueError("config.json dry_run must be true or false")
    if type(config["live_trading_enabled"]) is not bool:
        raise ValueError("config.json live_trading_enabled must be true or false")
    if not isinstance(config["underlying"], str):
        raise ValueError("config.json underlying must be a string")

    return config


def live_trading_is_enabled(config):
    return (
        config.get("dry_run", True) is False
        and config.get("live_trading_enabled", False) is True
        and os.environ.get("DHAN_ENABLE_LIVE_TRADING", "").strip().upper() == "YES"
    )


def require_live_trading_enabled(config):
    if not config["dry_run"] and not live_trading_is_enabled(config):
        raise RuntimeError(
            "Live trading is blocked: set dry_run=false, live_trading_enabled=true, "
            "and DHAN_ENABLE_LIVE_TRADING=YES to explicitly enable it"
        )


def dhan_access_token():
    token = os.environ.get("DHAN_ACCESS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Set DHAN_ACCESS_TOKEN in the environment before using the Dhan API")
    return token
