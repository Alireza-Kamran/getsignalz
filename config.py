"""Runtime settings. Contains NO secrets — safe to commit.

Values come from the process environment, filled from an owner-only env file
(default /etc/getsignal/secrets.env, mode 0600; override with GETSIGNAL_ENV).
A variable already set in the environment wins over the file, so systemd,
cron, a shell and CI can all inject their own.

Missing values become "" (or the default below) instead of raising, so the
test suite and CI can import every module without credentials. Code that
actually signs or posts must treat an empty value as "not configured".
"""
import os

ENV_FILE = os.environ.get("GETSIGNAL_ENV", "/etc/getsignal/secrets.env")


def _load_env_file(path):
    try:
        with open(path) as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())
    except FileNotFoundError:
        pass


_load_env_file(ENV_FILE)


def _get(name, default=""):
    return os.environ.get(name, default)


# ── Hyperliquid ──────────────────────────────────────────────
# Agent (API) wallet key: can trade, cannot withdraw.
HYPERLIQUID_PRIVATE_KEY = _get("HYPERLIQUID_PRIVATE_KEY")
# Master account address the agent trades for (queries must use this one).
HYPERLIQUID_ACCOUNT = _get("HYPERLIQUID_ACCOUNT")
USE_TESTNET = _get("USE_TESTNET", "1") == "1"

# ── Telegram ─────────────────────────────────────────────────
TELEGRAM_TOKEN = _get("TELEGRAM_TOKEN")
TELEGRAM_CHANNEL = _get("TELEGRAM_CHANNEL")
TELEGRAM_OWNER_ID = _get("TELEGRAM_OWNER_ID")


def missing():
    """Names of required settings that are empty (for health checks)."""
    names = ("HYPERLIQUID_PRIVATE_KEY", "HYPERLIQUID_ACCOUNT", "TELEGRAM_TOKEN",
             "TELEGRAM_CHANNEL", "TELEGRAM_OWNER_ID")
    return [n for n in names if not globals()[n]]
