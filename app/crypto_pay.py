"""Small async client for the official Crypto Pay API."""
import aiohttp


class CryptoPay:
    def __init__(self, token: str, testnet: bool = True):
        self.token = token
        self.base = "https://testnet-pay.crypt.bot/api" if testnet else "https://pay.crypt.bot/api"

    async def _request(self, method: str, payload: dict | None = None):
        if not self.token:
            raise RuntimeError("CRYPTO_PAY_TOKEN is not configured.")
        headers = {"Crypto-Pay-API-Token": self.token}
        timeout = aiohttp.ClientTimeout(total=25)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(f"{self.base}/{method}", json=payload or {}, headers=headers) as resp:
                try:
                    data = await resp.json()
                except Exception as exc:
                    raise RuntimeError(f"Crypto Pay returned non-JSON response (HTTP {resp.status}).") from exc
                if resp.status != 200 or not data.get("ok"):
                    error = data.get("error", data)
                    raise RuntimeError(f"Crypto Pay API error: {error}")
                return data.get("result")

    async def create_username_check(self, username: str, amount: str, asset: str = "USDT"):
        if not username:
            raise ValueError("A Telegram username is required for a username-pinned check.")
        return await self._request("createCheck", {
            "asset": asset,
            "amount": amount,
            "pin_to_username": username.lstrip("@"),
        })

