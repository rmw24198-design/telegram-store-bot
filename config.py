"""
Configuration module for the Telegram Digital Store Bot.

Loads environment variables from config.env (local dev) or from
OS environment variables (cloud platforms like Render, Railway).
"""

import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent / "config.env"
    if _env_path.exists():
        load_dotenv(_env_path)
        print("INFO: Loaded config from config.env")
    else:
        print("INFO: No config.env found, using OS environment variables")
except ImportError:
    print("INFO: python-dotenv not installed, using OS environment variables")


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# --- Required Settings ---

BOT_TOKEN: str = os.environ.get("BOT_TOKEN", "")
if not BOT_TOKEN or BOT_TOKEN == "your_bot_token_here":
    print("ERROR: BOT_TOKEN is not set. Set it as an environment variable or in config.env.")
    sys.exit(1)

_admin_chat_id_raw: str = os.environ.get("ADMIN_CHAT_ID", "") or "8909902924"
if _admin_chat_id_raw == "your_telegram_chat_id":
    print("ERROR: ADMIN_CHAT_ID is not set.")
    sys.exit(1)

try:
    ADMIN_CHAT_ID: int = int(_admin_chat_id_raw)
except ValueError:
    print(f"ERROR: ADMIN_CHAT_ID must be an integer, got '{_admin_chat_id_raw}'.")
    sys.exit(1)

# --- Payment Details ---
# UPI_ID here is only the FIRST-RUN default. The owner can change it any time
# from Telegram with:  /Nupi new@upi   (stored in MongoDB, no restart needed).

UPI_ID: str = os.environ.get("UPI_ID", "b77812532@okaxis")

# --- Display Settings ---

CURRENCY_SYMBOL: str = os.environ.get("CURRENCY_SYMBOL", "₹")
BOT_NAME: str = os.environ.get("BOT_NAME", "VIp Payment/Selling Bot")
SUPPORT_USERNAME: str = os.environ.get("SUPPORT_USERNAME", "@NawaabContactBot")

# --- Auto payment verification (BharatPe merchant API) ---
# Leave the three BHARATPE_* values empty to run in manual-approval-only mode.
# NEVER hard-code these values in the source code.

BHARATPE_MERCHANT_ID: str = os.environ.get("BHARATPE_MERCHANT_ID", "")
BHARATPE_TOKEN: str = os.environ.get("BHARATPE_TOKEN", "")
BHARATPE_COOKIE: str = os.environ.get("BHARATPE_COOKIE", "")
BHARATPE_API_URL: str = os.environ.get(
    "BHARATPE_API_URL",
    "https://payments-tesseract.bharatpe.in/api/v1/merchant/transactions",
)
AUTO_VERIFY_ENABLED: bool = _bool("AUTO_VERIFY", True) and bool(
    BHARATPE_MERCHANT_ID and BHARATPE_TOKEN
)
AUTO_VERIFY_MAX_ATTEMPTS: int = max(1, _int("AUTO_VERIFY_MAX_ATTEMPTS", 2))   # UTR tries before manual
AUTO_VERIFY_POLLS: int = max(1, _int("AUTO_VERIFY_POLLS", 3))                 # API checks per attempt
AUTO_VERIFY_POLL_INTERVAL: int = max(1, _int("AUTO_VERIFY_POLL_INTERVAL", 5)) # seconds between checks

# --- Database (MongoDB Atlas) ---

MONGODB_URI: str = os.environ.get("MONGODB_URI", "mongodb+srv://powerofsensei618_db_user:LuRAYxYPsif5ndvK@cluster0.rizt0nu.mongodb.net/") or os.environ.get("DATABASE_URL", "")
if not MONGODB_URI:
    print("ERROR: MONGODB_URI is not set. Set it as an environment variable or in config.env.")
    sys.exit(1)
if not MONGODB_URI.startswith(("mongodb://", "mongodb+srv://")):
    print("ERROR: MONGODB_URI must start with 'mongodb://' or 'mongodb+srv://'.")
    sys.exit(1)

# Own database name: this bot must NOT share data with the old Telegram Store bot
MONGODB_DB: str = os.environ.get("MONGODB_DB", "nawaab_premium_bot")

# $ price shown next to the ₹ price on the plan buttons:  ₹50 / 100 = $0.5
USD_RATE: float = float(os.environ.get("USD_RATE", "100") or 100)

print(f"INFO: Auto-verify {'ENABLED (BharatPe)' if AUTO_VERIFY_ENABLED else 'DISABLED (manual approval only)'}")
