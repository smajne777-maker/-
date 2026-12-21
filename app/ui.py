from html import escape
from os import getenv

EMOJI_FALLBACKS = {
    "diamond": "💎",
    "wallet": "👛",
    "gift": "🎁",
    "users": "👥",
    "profile": "👤",
    "earn": "🎁",
    "withdraw": "💸",
    "history": "📜",
    "help": "❔",
    "info": "ℹ️",
    "settings": "⚙️",
    "stats": "📊",
    "sponsors": "📢",
    "referrals": "🧑‍🤝‍🧑",
    "broadcast": "📨",
    "shield": "🛡️",
    "check": "✅",
    "cross": "❌",
    "back": "⬅️",
    "refresh": "🔄",
    "warning": "⚠️",
    "star": "⭐",
    "admin": "👑",
    "captcha": "🔐",
    "coin": "🪙",
    "clock": "🕒",
    "search": "🔎",
    "ban": "🚫",
    "link": "🔗",
}

ENV_KEYS = {
    "diamond": "EMOJI_DIAMOND_ID",
    "wallet": "EMOJI_WALLET_ID",
    "gift": "EMOJI_GIFT_ID",
    "users": "EMOJI_USERS_ID",
    "profile": "EMOJI_PROFILE_ID",
    "earn": "EMOJI_GIFT_ID",
    "withdraw": "EMOJI_WITHDRAW_ID",
    "history": "EMOJI_HISTORY_ID",
    "help": "EMOJI_HELP_ID",
    "info": "EMOJI_INFO_ID",
    "settings": "EMOJI_SETTINGS_ID",
    "stats": "EMOJI_STATS_ID",
    "sponsors": "EMOJI_SPONSORS_ID",
    "referrals": "EMOJI_REFERRALS_ID",
    "broadcast": "EMOJI_BROADCAST_ID",
    "shield": "EMOJI_SHIELD_ID",
    "check": "EMOJI_CHECK_ID",
    "cross": "EMOJI_CROSS_ID",
    "back": "EMOJI_BACK_ID",
    "refresh": "EMOJI_REFRESH_ID",
    "warning": "EMOJI_WARNING_ID",
    "star": "EMOJI_STAR_ID",
    "admin": "EMOJI_ADMIN_ID",
    "captcha": "EMOJI_CAPTCHA_ID",
    "coin": "EMOJI_COIN_ID",
    "clock": "EMOJI_CLOCK_ID",
    "search": "EMOJI_SEARCH_ID",
    "ban": "EMOJI_BAN_ID",
    "link": "EMOJI_LINK_ID",
}

def emoji(key: str) -> str:
    """Return Telegram custom emoji HTML when configured, otherwise Unicode."""
    fallback = EMOJI_FALLBACKS.get(key, "✨")
    env_key = ENV_KEYS.get(key)
    custom_id = getenv(env_key, "").strip() if env_key else ""
    if not custom_id:
        return fallback
    # Telegram requires a fallback emoji inside tg-emoji.
    return f'<tg-emoji emoji-id="{escape(custom_id, quote=True)}">{fallback}</tg-emoji>'

def custom_emoji_id(key: str) -> str | None:
    """Return a configured Telegram custom emoji ID for keyboard icons."""
    env_key = ENV_KEYS.get(key)
    value = getenv(env_key, "").strip() if env_key else ""
    return value or None


def add_button(builder, key: str, text: str, **kwargs):
    """Add a button with its matching Premium Emoji icon when available."""
    icon_id = custom_emoji_id(key)
    if icon_id:
        kwargs["icon_custom_emoji_id"] = icon_id
    builder.button(text=text, **kwargs)


def title(key: str, text: str) -> str:
    return f"{emoji(key)} <b>{escape(text)}</b>"
