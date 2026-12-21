import asyncio
import random
import re
from decimal import Decimal, InvalidOperation
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from .config import load_config
from .db import Database
from .crypto_pay import CryptoPay
from .ui import emoji, title, add_button

cfg = load_config()
db = Database(cfg.db_path)
crypto = CryptoPay(cfg.crypto_pay_token, cfg.crypto_pay_testnet)
bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

class Input(StatesGroup):
    captcha = State()
    amount = State()
    sponsor = State()
    setting_value = State()
    user_search = State()
    broadcast = State()
    add_admin = State()
    remove_admin = State()
    balance_adjust = State()

captcha_cache: dict[int, tuple[str, str]] = {}

def money(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"

def parse_money(value: str) -> int:
    amount = Decimal(value.replace(",", "."))
    if amount <= 0 or amount.as_tuple().exponent < -2:
        raise ValueError
    return int(amount * 100)

def is_admin(user_id: int) -> bool:
    return user_id in cfg.admin_ids or user_id in runtime_admins

runtime_admins: set[int] = set()

async def notify_admins(text: str):
    for admin_id in runtime_admins | cfg.admin_ids:
        try:
            await bot.send_message(admin_id, text)
        except Exception:
            pass

def main_menu():
    kb = InlineKeyboardBuilder()
    for key, text, data in [
        ("profile", "Профиль", "profile"), ("earn", "Заработать", "earn"),
        ("withdraw", "Вывод", "withdraw"),
        ("history", "История операций", "history"),
        ("help", "Помощь", "help"), ("info", "Информация", "info"),
    ]:
        add_button(kb, key, text, callback_data=data)
    kb.adjust(2, 2, 2, 2)
    return kb.as_markup()


def admin_menu():
    kb = InlineKeyboardBuilder()
    items = [
        ("stats", "Статистика", "adm:stats"), ("sponsors", "Спонсоры", "adm:sponsors"),
        ("users", "Пользователи", "adm:users"), ("referrals", "Рефералы", "adm:refs"),
        ("withdraw", "Выводы", "adm:payouts"), ("wallet", "Балансы", "adm:balances"),
        ("shield", "Антифрод", "adm:antifraud"), ("settings", "Настройки", "adm:settings"),
        ("broadcast", "Рассылка", "adm:broadcast"), ("users", "Администраторы", "adm:admins"),
    ]
    for key, text, data in items:
        add_button(kb, key, text, callback_data=data)
    kb.adjust(2, 2, 2, 2, 2)
    return kb.as_markup()


def back_button(target="home"):
    kb = InlineKeyboardBuilder()
    add_button(kb, "back", "Назад", callback_data=target)
    return kb.as_markup()

async def check_sponsors(user_id: int) -> tuple[bool, list]:
    sponsors = await db.sponsors()
    missing = []
    for sponsor in sponsors:
        try:
            member = await bot.get_chat_member(sponsor["chat_id"], user_id)
            if member.status in ("left", "kicked"):
                missing.append(sponsor)
        except Exception:
            missing.append(sponsor)
    return not missing, missing

async def show_sponsors(target: Message | CallbackQuery):
    sponsors = await db.sponsors()
    kb = InlineKeyboardBuilder()
    for s in sponsors:
        add_button(kb, "sponsors", s['title'] or s['chat_id'], url=s["join_url"])
    add_button(kb, "refresh", "Проверить подписку", callback_data="checksubs")
    kb.adjust(1)
    text = f"{emoji('sponsors')} Для продолжения подпишись на все каналы ниже, затем нажми «Проверить подписку»."
    if isinstance(target, Message):
        await target.answer(text, reply_markup=kb.as_markup())
    else:
        await target.message.edit_text(text, reply_markup=kb.as_markup())

def new_captcha():
    if random.choice(("math", "text")) == "math":
        a, b = random.randint(2, 18), random.randint(2, 18)
        return str(a + b), f"Реши пример: <b>{a} + {b} = ?</b>"
    code = "".join(random.choices("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", k=5))
    return code, f"Введи символы: <code>{code}</code>"

async def begin_captcha(message: Message):
    answer, prompt = new_captcha()
    captcha_cache[message.from_user.id] = (answer, "text" if answer.isalpha() else "math")
    await message.answer(
        f"{emoji('captcha')} <b>Добро пожаловать!</b>\n\nДля защиты от автоматических регистраций пройди проверку.\n\n" + prompt
    )
    await state_for_user(message.from_user.id, "captcha")

async def state_for_user(user_id: int, state_name: str):
    # FSM state is set by the handler where possible; this helper is intentionally a no-op.
    return

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    user = message.from_user
    payload = (message.text or "").split(maxsplit=1)
    referrer_id = None
    if len(payload) > 1 and payload[1].startswith("ref_"):
        try:
            candidate = int(payload[1][4:])
            if candidate != user.id:
                referrer_id = candidate
        except ValueError:
            pass
    await db.add_user(user.id, user.username, user.first_name or "", referrer_id)
    await notify_admins(f"🆕 Регистрация: @{user.username or 'без_username'} · ID <code>{user.id}</code>")
    record = await db.user(user.id)
    if record and record["qualified"]:
        await state.clear()
        await message.answer("С возвращением! Выбери нужный раздел:", reply_markup=main_menu())
        return
    if record and record["captcha_passed"]:
        await show_sponsors(message)
        return
    answer, prompt = new_captcha()
    captcha_cache[user.id] = (answer, "math" if answer.isdigit() else "text")
    await state.set_state(Input.captcha)
    await message.answer(
        f"{emoji('captcha')} <b>Добро пожаловать!</b>\n\nПройди проверку, чтобы продолжить.\n\n" + prompt
    )

@dp.message(Input.captcha)
async def captcha_answer(message: Message, state: FSMContext):
    item = captcha_cache.get(message.from_user.id)
    if not item:
        await start(message, state)
        return
    expected, kind = item
    supplied = (message.text or "").strip().upper()
    if supplied != expected.upper():
        answer, prompt = new_captcha()
        captcha_cache[message.from_user.id] = (answer, "math" if answer.isdigit() else "text")
        await message.answer("❌ Неверно. Попробуй новую капчу.\n\n" + prompt)
        return
    captcha_cache.pop(message.from_user.id, None)
    await db.set_captcha_passed(message.from_user.id)
    await state.clear()
    await show_sponsors(message)

@dp.callback_query(F.data == "checksubs")
async def checksubs(call: CallbackQuery):
    ok, missing = await check_sponsors(call.from_user.id)
    if not ok:
        await call.answer("Подписка найдена не на всех каналах.", show_alert=True)
        return
    rewarded = await db.qualify_user(call.from_user.id)
    await call.message.edit_text("✅ Проверка пройдена! Добро пожаловать.")
    await call.message.answer("Главное меню:", reply_markup=main_menu())
    if rewarded:
        inviter, amount = rewarded
        await bot.send_message(inviter, f"🎉 Твой реферал прошёл проверку. Начислено {money(amount)} USDT.")
        await notify_admins(f"🎁 Квалифицирован реферал {call.from_user.id}; пригласивший {inviter}; награда {money(amount)} USDT.")
    await call.answer()

@dp.callback_query(F.data == "home")
async def home(call: CallbackQuery):
    await call.message.edit_text(f"{emoji('diamond')} <b>Главное меню</b>", reply_markup=main_menu())

@dp.callback_query(F.data == "profile")
async def profile(call: CallbackQuery):
    user = await db.user(call.from_user.id)
    balance = await db.balance_cents(call.from_user.id)
    refs = await db.direct_referrals(call.from_user.id)
    await call.message.edit_text(
        f"{emoji('profile')} <b>Профиль</b>\nID: <code>{call.from_user.id}</code>\n"
        f"Username: @{call.from_user.username or 'не установлен'}\n"
        f"Баланс: <b>{money(balance)} USDT</b>\n"
        f"Приглашено: <b>{len(refs)}</b>",
        reply_markup=back_button()
    )

@dp.callback_query(F.data == "earn")
async def earn(call: CallbackQuery):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{call.from_user.id}"
    kb = InlineKeyboardBuilder()
    add_button(kb, "link", "Показать ссылку", callback_data="showlink")
    add_button(kb, "back", "Назад", callback_data="home")
    await call.message.edit_text(
        f"{emoji('gift')} <b>Приглашай друзей</b>\nЗа каждого приглашённого, который пройдёт проверку подписки, начисляется награда.\n\nСсылка находится по кнопке ниже.",
        reply_markup=kb.as_markup()
    )
    await call.answer()

@dp.callback_query(F.data == "showlink")
async def showlink(call: CallbackQuery):
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{call.from_user.id}"
    await call.message.answer(f"Твоя реферальная ссылка:\n<code>{link}</code>")

@dp.callback_query(F.data == "history")
async def history(call: CallbackQuery):
    rows = await db.history(call.from_user.id)
    if not rows:
        text = f"{emoji('history')} История операций пока пуста."
    else:
        lines = []
        for row in rows:
            sign = "+" if row["amount_cents"] > 0 else ""
            lines.append(f"• {sign}{money(row['amount_cents'])} USDT — {row['note']}")
        text = f"{emoji('history')} <b>История операций</b>\n" + "\n".join(lines)
    await call.message.edit_text(text, reply_markup=back_button())

@dp.callback_query(F.data == "help")
async def help_user(call: CallbackQuery):
    await call.message.edit_text(f"{emoji('help')} По вопросам работы бота обратись к администратору.", reply_markup=back_button())

@dp.callback_query(F.data == "info")
async def info(call: CallbackQuery):
    await call.message.edit_text(f"{emoji('info')} Реферальная программа начисляет бонус за прямого приглашённого после прохождения проверки подписки.", reply_markup=back_button())

@dp.callback_query(F.data == "withdraw")
async def withdraw(call: CallbackQuery, state: FSMContext):
    minimum = int(await db.setting("min_withdrawal_cents", "500"))
    balance = await db.balance_cents(call.from_user.id)
    if balance < minimum:
        await call.answer(f"Минимум {money(minimum)} USDT. Текущий баланс {money(balance)}.", show_alert=True)
        return
    await state.set_state(Input.amount)
    await call.message.answer(f"💸 Введи сумму вывода в USDT (минимум {money(minimum)}).")
    await call.answer()

def risk_assessment(user_id: int, username: str | None, referrals: list) -> tuple[int, list[str]]:
    score, reasons = 0, []
    if not username:
        score += 30
        reasons.append("нет username — невозможно создать username-pinned check")
    if len(referrals) >= 10:
        score += 20
        reasons.append("10+ прямых рефералов")
    recent = [r for r in referrals if r["created_at"]]
    if len(recent) >= 5:
        score += 20
        reasons.append("много приглашённых аккаунтов")
    return score, reasons

@dp.message(Input.amount)
async def amount_input(message: Message, state: FSMContext):
    try:
        amount = parse_money((message.text or "").strip())
    except (InvalidOperation, ValueError):
        await message.answer("Введи корректную сумму, например 5 или 12.50.")
        return
    user_id = message.from_user.id
    minimum = int(await db.setting("min_withdrawal_cents", "500"))
    balance = await db.balance_cents(user_id)
    if amount < minimum:
        await message.answer(f"Минимальная сумма: {money(minimum)} USDT.")
        return
    if amount > balance:
        await message.answer("Недостаточно средств на балансе.")
        return
    refs = await db.direct_referrals(user_id)
    score, reasons = risk_assessment(user_id, message.from_user.username, refs)
    threshold = int(await db.setting("risk_review_threshold", "50"))
    mode = await db.setting("payout_mode", "manual")
    review = score >= threshold or mode == "manual" or not message.from_user.username
    status = "review" if review else "processing"
    payout_id = await db.create_payout(
        user_id, message.from_user.username, amount, status, score, "; ".join(reasons)
    )
    # Reserve funds immediately to prevent duplicate pending withdrawals.
    await db.add_transaction(user_id, -amount, "payout_reserved",
                             f"Withdrawal request #{payout_id}", f"payout-reserve:{payout_id}")
    await state.clear()
    if review:
        await message.answer(f"✅ Заявка #{payout_id} отправлена администратору на проверку.")
        await notify_admins(
            f"💸 <b>Заявка на вывод #{payout_id}</b>\nПользователь: @{message.from_user.username or 'нет username'}\n"
            f"ID: <code>{user_id}</code>\nСумма: <b>{money(amount)} USDT</b>\n"
            f"Риск: <b>{score}</b>\nПричины: {', '.join(reasons) or 'не выявлены'}",
        )
        kb = InlineKeyboardBuilder()
        add_button(kb, "check", "Принять", callback_data=f"payout:approve:{payout_id}")
        add_button(kb, "cross", "Отклонить", callback_data=f"payout:decline:{payout_id}")
        kb.adjust(2)
        for admin_id in runtime_admins | cfg.admin_ids:
            try:
                await bot.send_message(admin_id, "Решение по заявке:", reply_markup=kb.as_markup())
            except Exception:
                pass
    else:
        try:
            result = await crypto.create_username_check(
                message.from_user.username, money(amount), "USDT"
            )
            await db.update_payout(payout_id, "check_created", str(result.get("check_id", "")))
            await message.answer(
                f"✅ Создан Crypto Pay чек для вывода #{payout_id}:\n{result.get('bot_check_url')}\n"
                "Получатель должен активировать чек в CryptoBot."
            )
            await notify_admins(f"✅ Автовыплата #{payout_id}: {money(amount)} USDT для @{message.from_user.username}.")
        except Exception as exc:
            await db.update_payout(payout_id, "review", None)
            await message.answer("⚠️ Автоматическая обработка не удалась. Заявка передана администратору.")
            await notify_admins(f"⚠️ Ошибка автоматической выплаты #{payout_id}: {str(exc)[:300]}")

@dp.callback_query(F.data.startswith("payout:"))
async def payout_decision(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        await call.answer("Недостаточно прав.", show_alert=True)
        return
    _, action, raw_id = call.data.split(":")
    payout_id = int(raw_id)
    payout = await db.payout(payout_id)
    if not payout or payout["status"] not in ("pending", "review"):
        await call.answer("Заявка уже обработана.", show_alert=True)
        return
    if action == "decline":
        await db.add_transaction(payout["user_id"], payout["amount_cents"],
                                 "payout_refund", f"Refund for rejected payout #{payout_id}",
                                 f"payout-refund:{payout_id}")
        await db.update_payout(payout_id, "declined")
        await bot.send_message(payout["user_id"], f"❌ Заявка #{payout_id} отклонена. Средства возвращены.")
    elif action == "approve":
        if not payout["username"]:
            await call.answer("У пользователя нет username. Нужна ручная обработка.", show_alert=True)
            return
        try:
            result = await crypto.create_username_check(payout["username"], money(payout["amount_cents"]), "USDT")
            await db.update_payout(payout_id, "check_created", str(result.get("check_id", "")))
            await bot.send_message(
                payout["user_id"],
                f"✅ Для заявки #{payout_id} создан Crypto Pay чек:\n{result.get('bot_check_url')}\n"
                "Активируй чек в CryptoBot, чтобы получить средства."
            )
        except Exception as exc:
            await call.answer("Ошибка Crypto Pay. Заявка оставлена на проверке.", show_alert=True)
            await notify_admins(f"Ошибка Crypto Pay для заявки #{payout_id}: {str(exc)[:250]}")
            return
    await call.message.edit_text(f"Заявка #{payout_id}: {action}")
    await call.answer("Готово")

@dp.message(Command("admin"))
async def admin_cmd(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(f"{emoji('settings')} <b>Админ-панель</b>", reply_markup=admin_menu())

@dp.callback_query(F.data.startswith("adm:"))
async def admin_sections(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        await call.answer("Недостаточно прав.", show_alert=True)
        return
    section = call.data.split(":", 1)[1]
    if section == "stats":
        s = await db.stats()
        await call.message.edit_text(
            f"{emoji('stats')} <b>Статистика</b>\nПользователей: {s['users']}\nПрошли проверку: {s['qualified']}\nЗаявок на вывод: {s['payouts']}",
            reply_markup=back_button("admhome"))
    elif section == "sponsors":
        sponsors = await db.sponsors()
        kb = InlineKeyboardBuilder()
        for sp in sponsors:
            add_button(kb, "cross", f"Удалить {sp['title'] or sp['chat_id']}", callback_data=f"spdel:{sp['id']}")
        add_button(kb, "sponsors", "Добавить канал", callback_data="spadd")
        add_button(kb, "back", "Назад", callback_data="admhome")
        kb.adjust(1)
        await call.message.edit_text(f"{emoji('sponsors')} <b>Спонсоры</b>\nДобавление: chat_id или @username | ссылка-приглашение", reply_markup=kb.as_markup())
    elif section == "settings":
        reward = int(await db.setting("referral_reward_cents", "0"))
        minimum = int(await db.setting("min_withdrawal_cents", "500"))
        mode = await db.setting("payout_mode", "manual")
        kb = InlineKeyboardBuilder()
        add_button(kb, "gift", "Изменить награду", callback_data="set:referral_reward_cents")
        add_button(kb, "withdraw", "Изменить минимум вывода", callback_data="set:min_withdrawal_cents")
        add_button(kb, "settings", f"Режим выплат: {mode}", callback_data="togglemode")
        add_button(kb, "back", "Назад", callback_data="admhome")
        kb.adjust(1)
        await call.message.edit_text(f"{emoji('settings')} <b>Настройки</b>\nНаграда: {money(reward)} USDT\nМинимум вывода: {money(minimum)} USDT\nРежим выплат: {mode}", reply_markup=kb.as_markup())
    elif section in ("users", "refs", "balances"):
        await state.update_data(search_mode=section)
        await state.set_state(Input.user_search)
        await call.message.answer(f"{emoji('search')} Введи Telegram ID или username пользователя.")
    elif section == "antifraud":
        rows = await db.pending_payouts()
        flagged = [p for p in rows if int(p['risk_score']) > 0 or p['status'] == 'review']
        if not flagged:
            await call.message.edit_text(f"{emoji('shield')} <b>Антифрод</b>\nПодозрительных заявок сейчас нет.", reply_markup=back_button("admhome"))
        else:
            lines = [f"#{p['id']} · @{p['username'] or 'нет username'} · {money(p['amount_cents'])} USDT · риск {p['risk_score']}\n{p['risk_reasons'] or 'причины не указаны'}" for p in flagged[:20]]
            await call.message.edit_text(f"{emoji('shield')} <b>Антифрод / заявки на проверке</b>\n\n" + "\n\n".join(lines), reply_markup=back_button("admhome"))
    elif section == "payouts":
        rows = await db.pending_payouts()
        if not rows:
            await call.message.edit_text("Нет заявок, ожидающих решения.", reply_markup=back_button("admhome"))
        else:
            for p in rows:
                kb = InlineKeyboardBuilder()
                add_button(kb, "check", "Принять", callback_data=f"payout:approve:{p['id']}")
                add_button(kb, "cross", "Отклонить", callback_data=f"payout:decline:{p['id']}")
                await call.message.answer(
                    f"Заявка #{p['id']} · @{p['username'] or 'нет username'} · {money(p['amount_cents'])} USDT\n"
                    f"Риск {p['risk_score']}: {p['risk_reasons'] or 'нет причин'}",
                    reply_markup=kb.as_markup())
            await call.message.answer("Конец списка.", reply_markup=back_button("admhome"))
    elif section == "broadcast":
        await state.set_state(Input.broadcast)
        await call.message.answer("Отправь текст рассылки одним сообщением.")
    elif section == "admins":
        rows = await db.admins()
        kb = InlineKeyboardBuilder()
        add_button(kb, "users", "Добавить администратора", callback_data="adminadd")
        add_button(kb, "ban", "Удалить администратора", callback_data="adminremove")
        add_button(kb, "back", "Назад", callback_data="admhome")
        await call.message.edit_text(f"{emoji('shield')} <b>Администраторы</b>\n" + "\n".join(str(r["user_id"]) for r in rows), reply_markup=kb.as_markup())
    await call.answer()

@dp.callback_query(F.data == "admhome")
async def admhome(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await call.message.edit_text(f"{emoji('settings')} <b>Админ-панель</b>", reply_markup=admin_menu())

@dp.callback_query(F.data == "spadd")
async def sponsor_add_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        await call.answer("Недостаточно прав.", show_alert=True)
        return
    await state.set_state(Input.sponsor)
    await call.message.answer("Отправь: chat_id или @username | ссылка на вступление")
    await call.answer()

@dp.message(Input.sponsor)
async def sponsor_add_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return
    try:
        chat_id, url = [x.strip() for x in (message.text or "").split("|", 1)]
        await db.add_sponsor(chat_id, url, chat_id)
        await message.answer("✅ Спонсор добавлен. Убедись, что бот — администратор канала.")
    except Exception:
        await message.answer("Формат неверный. Пример: @channel | https://t.me/channel")
    await state.clear()

@dp.callback_query(F.data.startswith("spdel:"))
async def sponsor_delete(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await db.remove_sponsor(int(call.data.split(":")[1]))
    await call.answer("Спонсор удалён.")
    await admin_sections_proxy(call)

async def admin_sections_proxy(call):
    sponsors = await db.sponsors()
    kb = InlineKeyboardBuilder()
    for sp in sponsors:
        add_button(kb, "cross", f"Удалить {sp['title'] or sp['chat_id']}", callback_data=f"spdel:{sp['id']}")
    add_button(kb, "sponsors", "Добавить канал", callback_data="spadd")
    add_button(kb, "back", "Назад", callback_data="admhome")
    kb.adjust(1)
    await call.message.edit_text(f"{emoji('sponsors')} <b>Спонсоры</b>", reply_markup=kb.as_markup())

@dp.callback_query(F.data.startswith("set:"))
async def setting_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    key = call.data.split(":", 1)[1]
    await state.update_data(setting_key=key)
    await state.set_state(Input.setting_value)
    await call.message.answer("Введи новое значение в USDT, например 2.50.")
    await call.answer()

@dp.message(Input.setting_value)
async def setting_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    try:
        raw = message.text.strip()
        if data["setting_key"] == "referral_reward_cents" and raw in ("0", "0.0", "0.00"):
            cents = 0
        else:
            cents = parse_money(raw)
        await db.set_setting(data["setting_key"], str(cents))
        await message.answer(f"{emoji('check')} Настройка сохранена.")
    except Exception:
        await message.answer("Некорректное значение.")
    await state.clear()

@dp.callback_query(F.data == "togglemode")
async def toggle_mode(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    mode = await db.setting("payout_mode", "manual")
    await db.set_setting("payout_mode", "auto" if mode == "manual" else "manual")
    await call.answer("Режим изменён.")
    # Re-open settings section
    reward = int(await db.setting("referral_reward_cents", "0"))
    minimum = int(await db.setting("min_withdrawal_cents", "500"))
    mode = await db.setting("payout_mode", "manual")
    kb = InlineKeyboardBuilder()
    add_button(kb, "gift", "Изменить награду", callback_data="set:referral_reward_cents")
    add_button(kb, "withdraw", "Изменить минимум вывода", callback_data="set:min_withdrawal_cents")
    add_button(kb, "settings", f"Режим выплат: {mode}", callback_data="togglemode")
    add_button(kb, "back", "Назад", callback_data="admhome")
    kb.adjust(1)
    await call.message.edit_text(f"{emoji('settings')} <b>Настройки</b>\nНаграда: {money(reward)} USDT\nМинимум вывода: {money(minimum)} USDT\nРежим выплат: {mode}", reply_markup=kb.as_markup())

@dp.message(Input.user_search)
async def user_search_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    rows = await db.users_search((message.text or "").strip())
    if not rows:
        await message.answer("Пользователь не найден.")
        await state.clear()
        return
    for u in rows:
        bal = await db.balance_cents(u["user_id"])
        refs = await db.direct_referrals(u["user_id"])
        kb = InlineKeyboardBuilder()
        add_button(kb, "referrals", f"Рефералы ({len(refs)})", callback_data=f"refs:{u['user_id']}")
        add_button(kb, "wallet", "Изменить баланс", callback_data=f"balance:{u['user_id']}")
        kb.adjust(1)
        await message.answer(
            f"👤 @{u['username'] or 'нет username'} · ID <code>{u['user_id']}</code>\n"
            f"Баланс: {money(bal)} USDT\nПриглашено: {len(refs)}",
            reply_markup=kb.as_markup())
    await state.clear()

@dp.callback_query(F.data.startswith("balance:"))
async def balance_adjust_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        await call.answer("Недостаточно прав.", show_alert=True)
        return
    target_id = int(call.data.split(":", 1)[1])
    await state.update_data(balance_target=target_id)
    await state.set_state(Input.balance_adjust)
    await call.message.answer("Введи изменение баланса со знаком: например 5.00 для начисления или -2.00 для списания.")
    await call.answer()

@dp.message(Input.balance_adjust)
async def balance_adjust_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    raw = (message.text or "").strip().replace(",", ".")
    try:
        amount = Decimal(raw)
        if amount == 0 or amount.as_tuple().exponent < -2:
            raise ValueError
        cents = int(amount * 100)
        target_id = int(data["balance_target"])
        await db.add_transaction(target_id, cents, "admin_adjustment", "Изменение баланса администратором", None)
        new_balance = await db.balance_cents(target_id)
        await message.answer(f"Изменение сохранено. Новый баланс: {money(new_balance)} USDT.")
        try:
            await bot.send_message(target_id, f"Администратор изменил баланс на {money(cents)} USDT. Текущий баланс: {money(new_balance)} USDT.")
        except Exception:
            pass
    except Exception:
        await message.answer("Некорректная сумма. Пример: 5.00 или -2.00.")
    await state.clear()

@dp.callback_query(F.data.startswith("refs:"))
async def show_user_refs(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    owner = int(call.data.split(":")[1])
    refs = await db.direct_referrals(owner)
    if not refs:
        await call.answer("Рефералов нет.", show_alert=True)
        return
    for r in refs:
        kb = InlineKeyboardBuilder()
        add_button(kb, "cross", "Отозвать реферала", callback_data=f"revoke:{r['user_id']}")
        await call.message.answer(
            f"Реферал @{r['username'] or 'нет username'} · ID {r['user_id']} · "
            f"Проверен: {'да' if r['qualified'] else 'нет'}",
            reply_markup=kb.as_markup())
    await call.answer()

@dp.callback_query(F.data.startswith("revoke:"))
async def revoke_ref(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    referred_id = int(call.data.split(":")[1])
    result = await db.revoke_referral(referred_id)
    if not result:
        await call.answer("Нечего отзывать или награда уже отозвана.", show_alert=True)
        return
    inviter, amount = result
    await call.answer(f"Реферал отозван. Списано {money(amount)} USDT.", show_alert=True)
    await bot.send_message(inviter, f"⚠️ Награда за реферала {referred_id} отозвана. Изменение баланса: -{money(amount)} USDT.")

@dp.message(Input.broadcast)
async def broadcast_finish(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    async with await db.connect() as conn:
        cur = await conn.execute("SELECT user_id FROM users WHERE blocked=0")
        rows = await cur.fetchall()
    sent = 0
    for row in rows:
        try:
            await bot.send_message(row["user_id"], message.text or "")
            sent += 1
        except Exception:
            pass
    await message.answer(f"📨 Рассылка завершена. Отправлено: {sent}.")
    await state.clear()

@dp.callback_query(F.data == "adminadd")
async def admin_add_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in cfg.admin_ids:
        await call.answer("Только главный администратор.", show_alert=True)
        return
    await state.set_state(Input.add_admin)
    await call.message.answer("Введи Telegram ID нового администратора.")
    await call.answer()

@dp.message(Input.add_admin)
async def admin_add_finish(message: Message, state: FSMContext):
    if message.from_user.id not in cfg.admin_ids:
        return
    try:
        user_id = int(message.text.strip())
        await db.add_admin(user_id)
        runtime_admins.add(user_id)
        await message.answer("✅ Администратор добавлен.")
    except Exception:
        await message.answer("Нужен числовой Telegram ID.")
    await state.clear()

@dp.callback_query(F.data == "adminremove")
async def admin_remove_start(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in cfg.admin_ids:
        await call.answer("Только главный администратор.", show_alert=True)
        return
    await state.set_state(Input.remove_admin)
    await call.message.answer("Введи Telegram ID администратора для удаления.")
    await call.answer()

@dp.message(Input.remove_admin)
async def admin_remove_finish(message: Message, state: FSMContext):
    if message.from_user.id not in cfg.admin_ids:
        return
    try:
        user_id = int(message.text.strip())
        await db.remove_admin(user_id)
        runtime_admins.discard(user_id)
        await message.answer("✅ Администратор удалён из базы.")
    except Exception:
        await message.answer("Нужен числовой Telegram ID.")
    await state.clear()

async def main():
    await db.init(cfg.default_reward, cfg.default_min_withdrawal, cfg.default_payout_mode)
    rows = await db.admins()
    runtime_admins.update(int(r["user_id"]) for r in rows)
    runtime_admins.update(cfg.admin_ids)
    for admin_id in cfg.admin_ids:
        await db.add_admin(admin_id)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
