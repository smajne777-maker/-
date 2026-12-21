import aiosqlite
from datetime import datetime, timezone

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

class Database:
    def __init__(self, path: str):
        self.path = path

    async def connect(self):
        db = await aiosqlite.connect(self.path)
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys=ON")
        return db

    async def init(self, reward: int, minimum: int, mode: str):
        async with await self.connect() as db:
            await db.executescript("""
            CREATE TABLE IF NOT EXISTS users(
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                referrer_id INTEGER,
                captcha_passed INTEGER NOT NULL DEFAULT 0,
                qualified INTEGER NOT NULL DEFAULT 0,
                referral_rewarded INTEGER NOT NULL DEFAULT 0,
                blocked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sponsors(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL UNIQUE,
                join_url TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transactions(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                kind TEXT NOT NULL,
                note TEXT NOT NULL,
                ref_key TEXT UNIQUE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payouts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                amount_cents INTEGER NOT NULL,
                status TEXT NOT NULL,
                risk_score INTEGER NOT NULL DEFAULT 0,
                risk_reasons TEXT NOT NULL DEFAULT '',
                provider_ref TEXT,
                created_at TEXT NOT NULL,
                decided_at TEXT
            );
            CREATE TABLE IF NOT EXISTS admins(
                user_id INTEGER PRIMARY KEY,
                role TEXT NOT NULL DEFAULT 'admin',
                added_at TEXT NOT NULL
            );
            """)
            defaults = {
                "referral_reward_cents": str(reward * 100),
                "min_withdrawal_cents": str(minimum * 100),
                "payout_mode": mode if mode in ("manual", "auto") else "manual",
                "currency": "USDT",
                "risk_review_threshold": "50",
            }
            for key, value in defaults.items():
                await db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
            await db.commit()

    async def setting(self, key: str, default: str = "") -> str:
        async with await self.connect() as db:
            cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
            row = await cur.fetchone()
            return row["value"] if row else default

    async def set_setting(self, key: str, value: str):
        async with await self.connect() as db:
            await db.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            await db.commit()

    async def user(self, user_id: int):
        async with await self.connect() as db:
            cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            return await cur.fetchone()

    async def add_user(self, user_id: int, username: str | None, first_name: str,
                       referrer_id: int | None):
        async with await self.connect() as db:
            cursor = await db.execute(
                """INSERT OR IGNORE INTO users(user_id,username,first_name,referrer_id,created_at)
                   VALUES(?,?,?,?,?)""",
                (user_id, username, first_name, referrer_id, now()),
            )
            inserted = cursor.rowcount == 1
            await db.execute(
                "UPDATE users SET username=?, first_name=? WHERE user_id=?",
                (username, first_name, user_id),
            )
            await db.commit()
            return inserted

    async def set_captcha_passed(self, user_id: int):
        async with await self.connect() as db:
            await db.execute("UPDATE users SET captcha_passed=1 WHERE user_id=?", (user_id,))
            await db.commit()

    async def sponsors(self):
        async with await self.connect() as db:
            cur = await db.execute("SELECT * FROM sponsors ORDER BY id")
            return await cur.fetchall()

    async def add_sponsor(self, chat_id: str, join_url: str, title: str):
        async with await self.connect() as db:
            await db.execute(
                "INSERT OR REPLACE INTO sponsors(chat_id,join_url,title) VALUES(?,?,?)",
                (chat_id, join_url, title),
            )
            await db.commit()

    async def remove_sponsor(self, sponsor_id: int):
        async with await self.connect() as db:
            await db.execute("DELETE FROM sponsors WHERE id=?", (sponsor_id,))
            await db.commit()

    async def qualify_user(self, user_id: int):
        async with await self.connect() as db:
            await db.execute("UPDATE users SET qualified=1 WHERE user_id=?", (user_id,))
            cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            user = await cur.fetchone()
            if not user or user["referral_rewarded"] or not user["referrer_id"]:
                await db.commit()
                return None
            reward = int(await self._setting_conn(db, "referral_reward_cents", "0"))
            if reward <= 0:
                await db.commit()
                return None
            inviter = int(user["referrer_id"])
            # New rewards first pay down a negative balance.
            await db.execute(
                "UPDATE users SET referral_rewarded=1 WHERE user_id=?", (user_id,)
            )
            await db.execute(
                """INSERT INTO transactions(user_id,amount_cents,kind,note,ref_key,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (inviter, reward, "referral_reward", f"Referral {user_id} qualified",
                 f"referral:{user_id}", now()),
            )
            await db.commit()
            return inviter, reward

    async def _setting_conn(self, db, key, default):
        cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
        row = await cur.fetchone()
        return row["value"] if row else default

    async def balance_cents(self, user_id: int) -> int:
        async with await self.connect() as db:
            cur = await db.execute(
                "SELECT COALESCE(SUM(amount_cents),0) AS bal FROM transactions WHERE user_id=?",
                (user_id,),
            )
            row = await cur.fetchone()
            return int(row["bal"])

    async def add_transaction(self, user_id: int, amount_cents: int, kind: str,
                              note: str, ref_key: str | None = None):
        async with await self.connect() as db:
            await db.execute(
                """INSERT INTO transactions(user_id,amount_cents,kind,note,ref_key,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (user_id, amount_cents, kind, note, ref_key, now()),
            )
            await db.commit()

    async def history(self, user_id: int, limit: int = 12):
        async with await self.connect() as db:
            cur = await db.execute(
                "SELECT * FROM transactions WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
            return await cur.fetchall()

    async def direct_referrals(self, user_id: int):
        async with await self.connect() as db:
            cur = await db.execute(
                "SELECT * FROM users WHERE referrer_id=? ORDER BY created_at DESC", (user_id,)
            )
            return await cur.fetchall()

    async def revoke_referral(self, referred_id: int):
        async with await self.connect() as db:
            cur = await db.execute("SELECT * FROM users WHERE user_id=?", (referred_id,))
            referred = await cur.fetchone()
            if not referred or not referred["referrer_id"] or not referred["referral_rewarded"]:
                return None
            inviter = int(referred["referrer_id"])
            ref_key = f"revoke:{referred_id}"
            cur = await db.execute("SELECT id FROM transactions WHERE ref_key=?", (ref_key,))
            if await cur.fetchone():
                return None
            cur = await db.execute(
                "SELECT amount_cents FROM transactions WHERE ref_key=?",
                (f"referral:{referred_id}",),
            )
            reward_row = await cur.fetchone()
            amount = int(reward_row["amount_cents"]) if reward_row else 0
            if amount:
                await db.execute(
                    """INSERT INTO transactions(user_id,amount_cents,kind,note,ref_key,created_at)
                       VALUES(?,?,?,?,?,?)""",
                    (inviter, -amount, "referral_revoked",
                     f"Reward revoked for referral {referred_id}", ref_key, now()),
                )
            await db.execute(
                "UPDATE users SET qualified=0 WHERE user_id=?",
                (referred_id,),
            )
            await db.commit()
            return inviter, amount

    async def create_payout(self, user_id: int, username: str | None, amount: int,
                            status: str, score: int, reasons: str) -> int:
        async with await self.connect() as db:
            cur = await db.execute(
                """INSERT INTO payouts(user_id,username,amount_cents,status,risk_score,risk_reasons,created_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (user_id, username, amount, status, score, reasons, now()),
            )
            payout_id = cur.lastrowid
            await db.commit()
            return int(payout_id)

    async def payout(self, payout_id: int):
        async with await self.connect() as db:
            cur = await db.execute("SELECT * FROM payouts WHERE id=?", (payout_id,))
            return await cur.fetchone()

    async def pending_payouts(self):
        async with await self.connect() as db:
            cur = await db.execute(
                "SELECT * FROM payouts WHERE status IN ('pending','review') ORDER BY id"
            )
            return await cur.fetchall()

    async def update_payout(self, payout_id: int, status: str, provider_ref: str | None = None):
        async with await self.connect() as db:
            await db.execute(
                "UPDATE payouts SET status=?,provider_ref=?,decided_at=? WHERE id=?",
                (status, provider_ref, now(), payout_id),
            )
            await db.commit()


    async def users_search(self, term: str):
        async with await self.connect() as db:
            clean = term.lstrip("@")
            if clean.isdigit():
                cur = await db.execute("SELECT * FROM users WHERE user_id=?", (int(clean),))
            else:
                cur = await db.execute(
                    "SELECT * FROM users WHERE username LIKE ? ORDER BY created_at DESC LIMIT 10",
                    (f"%{clean}%",),
                )
            return await cur.fetchall()

    async def stats(self):
        async with await self.connect() as db:
            result = {}
            for key, query in {
                "users": "SELECT COUNT(*) n FROM users",
                "qualified": "SELECT COUNT(*) n FROM users WHERE qualified=1",
                "payouts": "SELECT COUNT(*) n FROM payouts",
            }.items():
                cur = await db.execute(query)
                row = await cur.fetchone()
                result[key] = int(row["n"])
            return result

    async def admins(self):
        async with await self.connect() as db:
            cur = await db.execute("SELECT * FROM admins ORDER BY user_id")
            return await cur.fetchall()

    async def add_admin(self, user_id: int):
        async with await self.connect() as db:
            await db.execute(
                "INSERT OR REPLACE INTO admins(user_id,role,added_at) VALUES(?,?,?)",
                (user_id, "admin", now()),
            )
            await db.commit()

    async def remove_admin(self, user_id: int):
        async with await self.connect() as db:
            await db.execute("DELETE FROM admins WHERE user_id=?", (user_id,))
            await db.commit()
