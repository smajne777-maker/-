# Telegram Referral Bot — development build

Python 3.12+ · aiogram 3 · SQLite · Crypto Pay API

## Included

- Mixed math/text captcha and mandatory sponsor-channel membership check.
- Sponsor channel management in the admin panel. The bot must be an administrator in each channel.
- Direct referrals only; one-time reward after qualification.
- User profile, referral link, balance, transaction history and withdrawal requests.
- Crypto Pay is used only for USDT payouts. Manual and automatic withdrawal workflows create username-pinned Crypto Pay checks; no balance top-ups or deposits are available.
- Risk-review queue and admin notifications. Risk scores are signals for review, not proof of abuse.
- Admin panel: statistics, sponsors, user/referral search, payout queue, balance adjustments, anti-fraud review, settings, broadcasts and administrator management.
- Negative balances are allowed after referral reward revocation; later credits offset the debt.
- Premium Emoji are rendered in message text and inline keyboard icons using `icon_custom_emoji_id` where supported by the installed Bot API/aiogram version.

## Crypto Pay payouts

Crypto Pay is used only for withdrawals. This build uses `createCheck` with `pin_to_username` for username-based delivery. The recipient activates the check in CryptoBot. Users without a Telegram username require manual handling. Keep testnet enabled during testing and verify provider behavior and limits against the official API documentation before enabling live payouts.

## Setup

1. Create a Telegram bot and copy its token.
2. Copy `.env.example` to `.env`.
3. Set `BOT_TOKEN` and the owner's numeric Telegram ID in `ADMIN_IDS`.
4. Install dependencies: `pip install -r requirements.txt`.
5. Run: `python -m app.main`.

Keep `.env` private. Never share bot or Crypto Pay tokens in chat or commit them to source control. The real `.env` is intentionally excluded from the archive. Set `CRYPTO_PAY_TOKEN` to a token from your Crypto Pay app; never paste it into chat. The minimum withdrawal amount can be changed in the admin settings.

## Sponsor channels

Add a public channel as `@channel_username | https://t.me/channel_username`. For a private channel, use its numeric chat ID and invite link, for example `-1001234567890 | https://t.me/+invite_code`. The bot must be an administrator in every sponsor channel for membership checks to work.

## Crypto Pay test mode

Keep `CRYPTO_PAY_TESTNET=true` during development and use a test app token. Do not enable live payments until the complete payout flow, provider requirements, accounting, and applicable local requirements have been reviewed.

## Premium Emoji

Provided IDs are prefilled in `.env.example`. Copy the relevant `EMOJI_*_ID` values into your private `.env` if needed. The #22 Admin emoji was intentionally left unused. See `PREMIUM_EMOJI_MAP.md`.

## Important limitations

This is a development foundation, not a fully audited production payment system. Python syntax compilation is checked, but live Crypto Pay integration must still be verified on testnet with your own test app token before any production use. Before deployment, install dependencies and test every flow on testnet.

For production hardening, add automated database backups, structured logging, rate limits, monitoring, payout reconciliation, stronger anti-abuse controls, and an operational recovery plan. SQLite is suitable for a small initial deployment; consider PostgreSQL as usage grows.


## Premium Emoji в кнопках

Для иконок inline-кнопок используется поле Telegram Bot API `icon_custom_emoji_id`.
Установите зависимости из `requirements.txt` (aiogram 3.26.0+). В `.env` уже указаны
полученные Premium Emoji ID. Ключ `earn` использует тот же ID, что и `gift`; отдельный
ID для админ-панели не требуется. Для использования custom emoji бот должен иметь
соответствующее право Telegram (Premium у владельца бота либо дополнительные username
на Fragment). Если Telegram отклоняет ID/право, уберите соответствующий ID из `.env`.

## V8 payout-only integration

- Removed Crypto Pay invoice creation, deposit menus, deposit settings, invoice polling and payment-history screens.
- Crypto Pay remains connected only for username-pinned USDT withdrawal checks.
- Manual/automatic payout mode and the configurable minimum withdrawal remain available.

Test payouts on Crypto Pay testnet first. The live API token is intentionally not included.
