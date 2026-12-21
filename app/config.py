from dataclasses import dataclass
from os import getenv
from dotenv import load_dotenv

load_dotenv()

def _int_list(value: str) -> set[int]:
    result = set()
    for part in value.split(","):
        part = part.strip()
        if part:
            result.add(int(part))
    return result

@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: set[int]
    db_path: str
    crypto_pay_token: str
    crypto_pay_testnet: bool
    default_currency: str
    default_reward: int
    default_min_withdrawal: int
    default_payout_mode: str
    risk_review_threshold: int

def load_config() -> Config:
    token = getenv("BOT_TOKEN", "").strip()
    if not token or token == "PASTE_TELEGRAM_BOT_TOKEN_HERE":
        raise RuntimeError("Set BOT_TOKEN in .env before starting the bot.")
    return Config(
        bot_token=token,
        admin_ids=_int_list(getenv("ADMIN_IDS", "")),
        db_path=getenv("DB_PATH", "referral_bot.sqlite3"),
        crypto_pay_token=getenv("CRYPTO_PAY_TOKEN", "").strip(),
        crypto_pay_testnet=getenv("CRYPTO_PAY_TESTNET", "true").lower() == "true",
        default_currency=getenv("DEFAULT_CURRENCY", "USDT").upper(),
        default_reward=int(getenv("DEFAULT_REFERRAL_REWARD", "0")),
        default_min_withdrawal=int(getenv("DEFAULT_MIN_WITHDRAWAL", "5")),
        default_payout_mode=getenv("DEFAULT_PAYOUT_MODE", "manual").lower(),
        risk_review_threshold=int(getenv("RISK_REVIEW_THRESHOLD", "50")),
    )
