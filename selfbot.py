# -*- coding: utf-8 -*-
"""
mc1h selfbot - single file.

Run:   python selfbot.py
       (first run installs discord.py-self automatically if needed)

Prefix is "." - type .help in any chat to see every command.
Only YOUR messages trigger commands. Data is saved to selfbot_data.json
next to this file.

LTC data:   litecoinspace.org (primary), api.blockcypher.com (fallback)
Prices:     api.coingecko.com

WARNING: automating a user account is against Discord ToS and can get the
account banned. Never share this file - it contains your token.
"""

import ast
import asyncio
import collections
import json
import math
import operator
import os
import random
import re
import sys
import time
import traceback
import urllib.parse
from datetime import datetime


def _fatal(msg):
    """Print the problem and keep the window open (double-click on Windows closes instantly)."""
    print("\n[!] " + msg)
    try:
        input("\nPress Enter to exit...")
    except EOFError:
        pass
    sys.exit(1)


if sys.version_info < (3, 10):
    _fatal(f"Python {sys.version.split()[0]} is too old. Install Python 3.10+ from python.org.")


def _library_ok():
    try:
        import discord  # noqa: F401
        from discord.ext import commands  # noqa: F401
    except Exception:
        return False
    return getattr(discord, "__title__", "") == "discord.py-self"


def _auto_fix_library():
    """Swap normal discord.py (or nothing) for discord.py-self using THIS Python, then restart."""
    import subprocess
    py = sys.executable
    manual = (f'Fix it manually with:\n'
              f'    "{py}" -m pip uninstall -y discord.py discord py-cord\n'
              f'    "{py}" -m pip install -U --force-reinstall discord.py-self')
    if os.environ.get("SELFBOT_AUTOFIXED") == "1":
        _fatal("Auto-fix ran but discord.py-self still isn't working.\n" + manual)

    print("[*] Wrong/missing Discord library - fixing it automatically (takes a minute)...")
    print("    (the normal 'discord.py' can't log in with a user token, 'discord.py-self' can)\n")
    # both packages install into the same 'discord' folder, so remove the normal one first
    subprocess.call([py, "-m", "pip", "uninstall", "-y", "discord.py", "discord", "py-cord"])
    rc = subprocess.call([py, "-m", "pip", "install", "-U", "--force-reinstall", "discord.py-self"])
    if rc != 0:
        _fatal("pip install failed (see the errors above).\n" + manual)

    print("\n[*] Library fixed - restarting the selfbot...\n")
    env = dict(os.environ, SELFBOT_AUTOFIXED="1")
    sys.exit(subprocess.call([py, os.path.abspath(__file__)] + sys.argv[1:], env=env))


if not _library_ok():
    _auto_fix_library()

import aiohttp  # noqa: E402  (installed with discord.py-self)
import discord  # noqa: E402
from discord.ext import commands  # noqa: E402

# ============================================================================
# CONFIG
# ============================================================================
TOKEN = "PASTE_YOUR_TOKEN_HERE"   # your Discord account token - never commit/share it
PREFIX = "."
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "selfbot_data.json")

AFK_REPLY_COOLDOWN = 60      # seconds between AFK auto-replies in the same channel
AUTOAI_USER_COOLDOWN = 8     # min seconds between auto-answers to the SAME person
AUTOAI_MIN_GAP = 3           # min seconds between any two auto-answers in a channel
AUTOAI_MAX_LEN = 700         # cap an auto-answer's length
AUTO_UNAFK = True            # typing a normal (non-command) message turns AFK off
HELP_DELETE_AFTER = 90       # .help output deletes itself after this many seconds
TEMP_DELETE_AFTER = 8        # short confirmations delete themselves after this
PURGE_MAX = 100              # max messages .purge can delete at once
MSG_LIMIT = 1900             # Discord limit is 2000, keep some margin

TX_SHOW = 3                  # how many transactions .transactions shows
WATCH_INTERVAL = 20          # seconds between blockchain checks in .watch
WATCH_DEFAULT_MIN = 30       # .watch default duration (minutes)
WATCH_MAX_MIN = 180          # .watch max duration (minutes)
PRICE_CACHE_SECONDS = 60     # cache CoinGecko prices this long

ESPLORA = "https://litecoinspace.org/api"
BLOCKCYPHER = "https://api.blockcypher.com/v1/ltc/main"
COINGECKO = "https://api.coingecko.com/api/v3"
COINBASE_RATES = "https://api.coinbase.com/v2/exchange-rates?currency=USD"
EXPLORER_TX = "https://litecoinspace.org/tx/{}"
EXPLORER_ADDR = "https://litecoinspace.org/address/{}"
QR_API = "https://api.qrserver.com/v1/create-qr-code/?size=300x300&margin=12&data={}"

# Your Chilly AI gateway (Ollama behind a cookie-authed proxy)
AI_BASE = "https://nice-tree.nyc.boxd.sh"
AI_DEFAULT_MODEL = "llama3.2:3b"
AI_TIMEOUT = 120            # seconds to wait for a reply
AI_MAX_CHARS = 8000         # per-channel conversation memory budget

DEFAULT_AFK_MESSAGE = "I'll get back to you soon."

# Emoji + display name used when sending a payment method (.cashapp, .ltc, ...)
PAYMENT_STYLES = {
    "cashapp":   ("💚", "💸", "Cash App"),
    "ca":        ("💚", "💸", "Cash App"),
    "paypal":    ("💙", "🅿️", "PayPal"),
    "pp":        ("💙", "🅿️", "PayPal"),
    "venmo":     ("🩵", "💠", "Venmo"),
    "zelle":     ("💜", "⚡", "Zelle"),
    "applepay":  ("🤍", "🍎", "Apple Pay"),
    "chime":     ("💚", "🔔", "Chime"),
    "btc":       ("🟠", "₿", "Bitcoin"),
    "bitcoin":   ("🟠", "₿", "Bitcoin"),
    "ltc":       ("⚪", "🪙", "Litecoin"),
    "litecoin":  ("⚪", "🪙", "Litecoin"),
    "eth":       ("🔷", "💎", "Ethereum"),
    "ethereum":  ("🔷", "💎", "Ethereum"),
    "sol":       ("🟣", "🌞", "Solana"),
    "solana":    ("🟣", "🌞", "Solana"),
    "usdt":      ("🟢", "💵", "USDT"),
    "usdc":      ("🔵", "💵", "USDC"),
    "robux":     ("🟩", "🎮", "Robux"),
}
DEFAULT_PAYMENT_STYLE = ("💰", "✨", None)
QR_URI_SCHEMES = {"ltc": "litecoin", "litecoin": "litecoin", "btc": "bitcoin", "bitcoin": "bitcoin",
                  "eth": "ethereum", "ethereum": "ethereum", "sol": "solana", "solana": "solana"}

# CoinGecko ids for .price / .convert
COIN_IDS = {
    "ltc": "litecoin", "btc": "bitcoin", "eth": "ethereum", "sol": "solana", "usdt": "tether",
    "usdc": "usd-coin", "doge": "dogecoin", "xmr": "monero", "trx": "tron", "bnb": "binancecoin",
    "xrp": "ripple", "ada": "cardano", "ton": "the-open-network", "matic": "polygon-ecosystem-token",
}
COIN_NAMES = {v: k.upper() for k, v in COIN_IDS.items()}
FIATS = {"usd": "$", "eur": "€", "gbp": "£", "cad": "C$", "aud": "A$"}

# ============================================================================
# DATA (saved to disk)
# ============================================================================
DEFAULT_DATA = {
    "payments": {},            # method -> address
    "afk": False,
    "afk_since": 0,
    "afk_message": DEFAULT_AFK_MESSAGE,
    "notes": [],
    "ai_model": "llama3.2:3b",  # which model .ai uses
    "ai_system": "",            # optional system prompt for the AI
}


def load_data():
    data = json.loads(json.dumps(DEFAULT_DATA))
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k in DEFAULT_DATA:
                    if k in saved and isinstance(saved[k], type(DEFAULT_DATA[k])):
                        data[k] = saved[k]
        except (OSError, ValueError) as e:
            print(f"[!] Could not read {DATA_FILE} ({e}); starting with defaults.")
    return data


def save_data():
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(DATA, f, indent=2, ensure_ascii=False)
    os.replace(tmp, DATA_FILE)


DATA = load_data()

# runtime-only state
START_TIME = time.time()
BOT_NONCES = set()          # nonces of messages the bot itself sent (so AUTO_UNAFK ignores them)
_PROCESSED = collections.deque(maxlen=400)   # recent message ids, so each is handled at most once


def _already_processed(message_id):
    """True if this message id was already handled (gateway can replay on reconnect/resume)."""
    if message_id in _PROCESSED:
        return True
    _PROCESSED.append(message_id)
    return False
AFK_LAST_REPLY = {}         # channel_id -> last auto-reply time
AFK_PINGS = []              # who pinged/DMed you while AFK
SNIPES = {}                 # channel_id -> last deleted message info
EDIT_SNIPES = {}            # channel_id -> last edited message info
REMINDERS = set()           # running reminder tasks
WATCHES = {}                # channel_id -> (task, address)
AI_HISTORY = {}             # channel_id -> [{role, content}, ...] short conversation memory
AI_LOCK = asyncio.Lock()    # one AI request at a time (the gateway runs one model)
_ai_authed = False          # whether we've fetched the login cookie yet
AUTO_AI = {}                # channel_id -> "mention" | "all"  (in-memory: off on restart, on purpose)
AUTOAI_LAST = {}            # channel_id -> last auto-answer time
AUTOAI_USER_LAST = {}       # (channel_id, user_id) -> last auto-answer time

# ============================================================================
# HELP TEXT - one place, used by .help and by error messages
# category, usage, description
# ============================================================================
HELP = {
    # Payments
    "setpayment":    ("💳 Payments", "setpayment <method> <address>", "Save a payment. Ex: `.setpayment cashapp $eeuru`"),
    "<method>":      ("💳 Payments", "<method>", "Send a saved payment with emoji. Ex: `.cashapp`, `.ltc`"),
    "setltc":        ("💳 Payments", "setltc <address>", "Save your LTC address (checked first). Also makes `.ltc` work"),
    "payments":      ("💳 Payments", "payments", "List your saved payments"),
    "delpayment":    ("💳 Payments", "delpayment <method>", "Delete a saved payment"),
    "allpay":        ("💳 Payments", "allpay", "Send all your payments in one message"),
    "qr":            ("💳 Payments", "qr [method]", "Send a scannable QR code for a payment (default: ltc)"),
    # Crypto
    "transactions":  ("🪙 Crypto", "transactions [address]", f"Last {TX_SHOW} LTC transactions (your LTC if empty), live from the blockchain"),
    "balance":       ("🪙 Crypto", "balance [address]", "LTC balance + USD value (your LTC if empty)"),
    "tx":            ("🪙 Crypto", "tx <txid>", "Check one transaction: confirmations, amount, fee"),
    "watch":         ("🪙 Crypto", "watch [address] [minutes]", f"Alerts here when LTC arrives + when it confirms (default {WATCH_DEFAULT_MIN}m)"),
    "unwatch":       ("🪙 Crypto", "unwatch", "Stop watching in this channel"),
    "price":         ("🪙 Crypto", "price [coins...]", "Live price + 24h change. Ex: `.price`, `.price btc eth`"),
    "convert":       ("🪙 Crypto", "convert <amount> <from> <to>", "Ex: `.convert 20 usd ltc`, `.convert 0.5 ltc usd`"),
    # AI
    "ai":            ("🤖 AI", "ai <message>", "Ask your Chilly AI. Remembers the chat in this channel"),
    "autoai":        ("🤖 AI", "autoai <on|all|off>", "Auto-answer as you in this channel. `on`=when pinged/DMed, `all`=everyone"),
    "aimodel":       ("🤖 AI", "aimodel [name]", "List AI models, or switch (e.g. `.aimodel qwen2.5:7b`)"),
    "aireset":       ("🤖 AI", "aireset", "Clear the AI's memory in this channel"),
    "setaiprompt":   ("🤖 AI", "setaiprompt <text|off>", "Give the AI a persona/instructions (`off` clears it)"),
    # AFK
    "setafkmessage": ("💤 AFK", "setafkmessage <message>", "Set your AFK message"),
    "afk":           ("💤 AFK", "afk [message]", "Go AFK: auto-replies to DMs and pings"),
    "unafk":         ("💤 AFK", "unafk", "Come back and see who pinged you"),
    # Utility
    "help":          ("🛠️ Utility", "help [command]", "This list, or details for one command"),
    "ping":          ("🛠️ Utility", "ping", "Latency"),
    "uptime":        ("🛠️ Utility", "uptime", "How long the selfbot has been running"),
    "purge":         ("🛠️ Utility", "purge <amount>", f"Delete your last messages here (max {PURGE_MAX})"),
    "snipe":         ("🛠️ Utility", "snipe", "Last deleted message in this channel"),
    "editsnipe":     ("🛠️ Utility", "editsnipe", "Last edited message (before/after)"),
    "userinfo":      ("🛠️ Utility", "userinfo [@user]", "Account age, ID, join date - spot scam alts"),
    "avatar":        ("🛠️ Utility", "avatar [@user]", "Get someone's avatar"),
    "serverinfo":    ("🛠️ Utility", "serverinfo", "Info about this server"),
    "status":        ("🛠️ Utility", "status <online|idle|dnd|invisible>", "Change your status"),
    "customstatus":  ("🛠️ Utility", "customstatus <text>", "Set your custom status"),
    "clearstatus":   ("🛠️ Utility", "clearstatus", "Remove your custom status"),
    "calc":          ("🛠️ Utility", "calc <expression>", "Calculator. Ex: `.calc 25*4/3`"),
    "remind":        ("🛠️ Utility", "remind <time> <text>", "Reminder (30s, 10m, 2h, 1d). Ex: `.remind 10m check trade`"),
    "timestamp":     ("🛠️ Utility", "timestamp [time]", "Live Discord timestamp. Ex: `.timestamp 2h`"),
    "note":          ("🛠️ Utility", "note <text>", "Save a private note"),
    "notes":         ("🛠️ Utility", "notes", "Show your notes"),
    "delnote":       ("🛠️ Utility", "delnote <number>", "Delete a note"),
}
CATEGORY_ORDER = ["💳 Payments", "🪙 Crypto", "🤖 AI", "💤 AFK", "🛠️ Utility"]


# ============================================================================
# BOT
# ============================================================================
class SelfBot(commands.Bot):
    async def close(self):
        for task, _ in list(WATCHES.values()):
            task.cancel()
        for task in list(REMINDERS):
            task.cancel()
        await close_http()
        await super().close()


bot = SelfBot(command_prefix=PREFIX, self_bot=True, help_command=None, case_insensitive=True)


def _new_nonce():
    n = str(discord.utils.time_snowflake(discord.utils.utcnow()) + random.randint(0, 4095))
    BOT_NONCES.add(n)
    if len(BOT_NONCES) > 500:
        BOT_NONCES.clear()
        BOT_NONCES.add(n)
    return n


async def out(channel, content, **kwargs):
    """Every message the bot sends goes through here so AUTO_UNAFK ignores it."""
    return await channel.send(content, nonce=_new_nonce(), **kwargs)


async def out_long(channel, text, **kwargs):
    """Send text split into chunks under the Discord limit (split on lines)."""
    chunk = ""
    for line in text.split("\n"):
        while len(line) > MSG_LIMIT:
            if chunk:
                await out(channel, chunk, **kwargs)
                chunk = ""
            await out(channel, line[:MSG_LIMIT], **kwargs)
            line = line[MSG_LIMIT:]
        if len(chunk) + len(line) + 1 > MSG_LIMIT:
            await out(channel, chunk, **kwargs)
            chunk = ""
        chunk += line + "\n"
    if chunk.strip():
        await out(channel, chunk, **kwargs)


async def temp(ctx, text, seconds=TEMP_DELETE_AFTER):
    await out(ctx.channel, text, delete_after=seconds)


def usage(name):
    entry = HELP.get(name)
    return f"`{PREFIX}{entry[1]}`" if entry else f"`{PREFIX}{name}`"


def fmt_duration(seconds):
    seconds = int(seconds)
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        if seconds >= size or (unit == "s" and not parts):
            parts.append(f"{seconds // size}{unit}")
            seconds %= size
    return " ".join(parts)


def parse_duration(text):
    """'10m', '1h30m', '45s', '2d' -> seconds, or None."""
    text = text.lower().strip()
    if not re.fullmatch(r"(\d+[smhd])+", text):
        return None
    sizes = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return sum(int(n) * sizes[u] for n, u in re.findall(r"(\d+)([smhd])", text))


def payment_text(method, address):
    heart, icon, pretty = PAYMENT_STYLES.get(method, DEFAULT_PAYMENT_STYLE)
    name = pretty or method.capitalize()
    return f"### {heart} {icon} {name} {icon} {heart}\n> ➜ `{address}`"


# ============================================================================
# HTTP + LITECOIN + PRICES
# ============================================================================
class ApiError(Exception):
    pass


_HTTP = None


async def http():
    global _HTTP
    if _HTTP is None or _HTTP.closed:
        _HTTP = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=15),
            headers={"User-Agent": "Mozilla/5.0 (selfbot)", "Accept": "application/json"},
            trust_env=True,   # respect system proxy settings
        )
    return _HTTP


async def close_http():
    if _HTTP is not None and not _HTTP.closed:
        await _HTTP.close()


async def get_json(url, text=False):
    session = await http()
    try:
        async with session.get(url) as r:
            if r.status == 429:
                raise ApiError("rate limited, try again in a minute")
            if r.status in (400, 404):
                raise ApiError("not found")
            if r.status != 200:
                raise ApiError(f"HTTP {r.status}")
            return await r.text() if text else await r.json(content_type=None)
    except asyncio.TimeoutError:
        raise ApiError("timed out")
    except aiohttp.ClientError as e:
        raise ApiError(f"connection error ({type(e).__name__})")


LTC_ADDR_RE = re.compile(r"^(?:[LM3][a-km-zA-HJ-NP-Z1-9]{25,34}|ltc1[02-9ac-hj-np-z]{8,87})$")
TXID_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def clean_ltc_address(addr):
    """Return a normalized LTC address or None."""
    addr = addr.strip().strip("<>`")
    if addr.lower().startswith("litecoin:"):
        addr = addr.split(":", 1)[1].split("?", 1)[0]
    if addr.lower().startswith("ltc1"):
        addr = addr.lower()
    return addr if LTC_ADDR_RE.match(addr) else None


def ltc_amount(litoshis, sign=False):
    s = f"{abs(litoshis) / 1e8:.8f}".rstrip("0").rstrip(".")
    if sign:
        s = ("+" if litoshis >= 0 else "-") + s
    elif litoshis < 0:
        s = "-" + s
    return s


def usd(value):
    return f"${value:,.2f}"


def short_id(txid):
    return f"{txid[:8]}…{txid[-6:]}"


def conf_badge(n):
    if n <= 0:
        return "⏳ unconfirmed"
    if n < 6:
        return f"🟡 {n} conf"
    return f"✅ {n:,} conf"


def _iso_to_unix(s):
    if not s:
        return None
    s = re.sub(r"\.\d+", "", s).replace("Z", "+00:00")
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except ValueError:
        return None


# --- litecoinspace.org (esplora API) ---------------------------------------
async def _esplora_tip():
    return int(await get_json(f"{ESPLORA}/blocks/tip/height", text=True))


def _esplora_norm(tx, tip, addr=None):
    st = tx.get("status") or {}
    conf = (tip - st["block_height"] + 1) if st.get("confirmed") and st.get("block_height") else 0
    recv = sum(o.get("value", 0) for o in tx.get("vout", []) if addr and o.get("scriptpubkey_address") == addr)
    sent = sum((i.get("prevout") or {}).get("value", 0) for i in tx.get("vin", [])
               if addr and (i.get("prevout") or {}).get("scriptpubkey_address") == addr)
    return {
        "txid": tx["txid"],
        "net": recv - sent,
        "confirmations": max(conf, 0),
        "time": st.get("block_time"),
        "fee": tx.get("fee"),
        "outputs": [(o.get("scriptpubkey_address") or o.get("scriptpubkey_type", "?"), o.get("value", 0))
                    for o in tx.get("vout", [])],
        "total_out": sum(o.get("value", 0) for o in tx.get("vout", [])),
    }


async def _esplora_txs(addr, limit):
    txs = await get_json(f"{ESPLORA}/address/{addr}/txs")
    tip = await _esplora_tip()
    return [_esplora_norm(t, tip, addr) for t in txs[:limit]]


async def _esplora_balance(addr):
    d = await get_json(f"{ESPLORA}/address/{addr}")
    c, m = d["chain_stats"], d["mempool_stats"]
    return {
        "confirmed": c["funded_txo_sum"] - c["spent_txo_sum"],
        "pending": m["funded_txo_sum"] - m["spent_txo_sum"],
        "tx_count": c["tx_count"] + m["tx_count"],
        "received": c["funded_txo_sum"],
    }


async def _esplora_tx(txid):
    tx = await get_json(f"{ESPLORA}/tx/{txid}")
    return _esplora_norm(tx, await _esplora_tip())


# --- blockcypher (fallback) --------------------------------------------------
def _bc_norm(tx, addr=None):
    recv = sum(o.get("value", 0) for o in tx.get("outputs", []) if addr and addr in (o.get("addresses") or []))
    sent = sum(i.get("output_value", 0) for i in tx.get("inputs", []) if addr and addr in (i.get("addresses") or []))
    return {
        "txid": tx["hash"],
        "net": recv - sent,
        "confirmations": tx.get("confirmations", 0),
        "time": _iso_to_unix(tx.get("confirmed")) if tx.get("confirmations") else None,
        "fee": tx.get("fees"),
        "outputs": [((o.get("addresses") or ["?"])[0], o.get("value", 0)) for o in tx.get("outputs", [])],
        "total_out": tx.get("total", sum(o.get("value", 0) for o in tx.get("outputs", []))),
    }


async def _bc_txs(addr, limit):
    d = await get_json(f"{BLOCKCYPHER}/addrs/{addr}/full?limit={limit}&txlimit=100")
    return [_bc_norm(t, addr) for t in d.get("txs", [])[:limit]]


async def _bc_balance(addr):
    d = await get_json(f"{BLOCKCYPHER}/addrs/{addr}/balance")
    return {"confirmed": d["balance"], "pending": d.get("unconfirmed_balance", 0),
            "tx_count": d.get("final_n_tx", d.get("n_tx", 0)), "received": d.get("total_received", 0)}


async def _bc_tx(txid):
    return _bc_norm(await get_json(f"{BLOCKCYPHER}/txs/{txid}?limit=50"))


async def _with_fallback(primary, fallback, *args):
    try:
        return await primary(*args)
    except (ApiError, KeyError, TypeError, ValueError) as e1:
        try:
            return await fallback(*args)
        except (ApiError, KeyError, TypeError, ValueError) as e2:
            if str(e1) == str(e2):
                raise ApiError(str(e1))
            raise ApiError(f"{e1} / {e2}")


async def ltc_txs(addr, limit=TX_SHOW):
    return await _with_fallback(_esplora_txs, _bc_txs, addr, limit)


async def ltc_balance(addr):
    return await _with_fallback(_esplora_balance, _bc_balance, addr)


async def ltc_tx(txid):
    return await _with_fallback(_esplora_tx, _bc_tx, txid)


# --- CoinGecko prices ------------------------------------------------------------
_PRICE_CACHE = {}   # (ids, vs) -> (time, data)
_CG_BLOCKED_UNTIL = 0.0


async def _coinbase_prices(ids, vs):
    """Fallback: Coinbase exchange rates (no 24h change). Same shape as CoinGecko."""
    try:
        rates = (await get_json(COINBASE_RATES))["data"]["rates"]
    except (KeyError, TypeError):
        raise ApiError("bad price data")
    result = {}
    for cid in ids:
        r = rates.get(COIN_NAMES.get(cid, cid).upper())
        if not r or float(r) == 0:
            continue
        usd_price = 1 / float(r)
        d = {}
        for v in vs:
            if v == "usd":
                d["usd"] = usd_price
            elif rates.get(v.upper()):
                d[v] = usd_price * float(rates[v.upper()])
        result[cid] = d
    return result


async def prices(ids, vs=("usd",)):
    """{coingecko_id: {'usd': .., 'eur': .., 'usd_24h_change': ..}} - CoinGecko, Coinbase fallback."""
    global _CG_BLOCKED_UNTIL
    key = (tuple(sorted(set(ids))), tuple(sorted(set(vs))))
    hit = _PRICE_CACHE.get(key)
    if hit and time.time() - hit[0] < PRICE_CACHE_SECONDS:
        return hit[1]
    data = None
    if time.time() >= _CG_BLOCKED_UNTIL:
        url = (f"{COINGECKO}/simple/price?ids={','.join(key[0])}&vs_currencies={','.join(key[1])}"
               f"&include_24hr_change=true")
        try:
            data = await get_json(url)
        except ApiError as e:
            if "rate limited" in str(e):
                _CG_BLOCKED_UNTIL = time.time() + 90   # don't hammer it, use Coinbase meanwhile
    if not isinstance(data, dict) or not data:
        data = await _coinbase_prices(key[0], key[1])
    _PRICE_CACHE[key] = (time.time(), data)
    return data


async def ltc_usd_price():
    """LTC price in USD, or None if the price API is down (never blocks a lookup)."""
    try:
        return (await prices(["litecoin"]))["litecoin"]["usd"]
    except (ApiError, KeyError):
        return None


def coin_id(sym):
    sym = sym.lower()
    return COIN_IDS.get(sym, sym)


def with_usd(litoshis, price):
    return f" (~{usd(abs(litoshis) / 1e8 * price)})" if price else ""


def resolve_ltc_address(arg):
    """Address from argument, else the saved LTC. Returns (address, error_text)."""
    if arg:
        a = clean_ltc_address(arg)
        if a:
            return a, None
        if arg.lower().startswith("ltcmweb"):
            return None, "❌ MWEB addresses are private - their transactions can't be looked up."
        return None, f"❌ `{arg[:60]}` isn't a valid LTC address."
    saved = DATA["payments"].get("ltc")
    if saved:
        return saved, None
    return None, f"❌ No LTC saved. Use `{PREFIX}setltc <address>` or give an address."


# ============================================================================
# CHILLY AI (Ollama gateway, cookie-authed)
# ============================================================================
async def _ai_auth(force=False):
    """Fetch the login cookie once; the shared session keeps it in its cookie jar."""
    global _ai_authed
    if _ai_authed and not force:
        return
    session = await http()
    async with session.get(AI_BASE + "/", timeout=aiohttp.ClientTimeout(total=20)) as r:
        await r.read()
    _ai_authed = True


async def ai_models():
    await _ai_auth()
    session = await http()
    for attempt in (1, 2):
        async with session.get(AI_BASE + "/api/tags", timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status == 401 and attempt == 1:
                await _ai_auth(force=True)
                continue
            if r.status == 401:
                raise ApiError("AI gateway rejected the login cookie — open the Chilly AI link in a browser once.")
            if r.status != 200:
                raise ApiError(f"HTTP {r.status}")
            data = await r.json(content_type=None)
        return [m["name"] for m in data.get("models", []) if m.get("name")]
    return []


async def ai_chat(model, messages):
    """Non-streaming chat. Returns the assistant's reply text."""
    await _ai_auth()
    session = await http()
    body = {"model": model, "stream": False, "messages": messages, "options": {"num_ctx": 4096}}
    try:
        for attempt in (1, 2):
            async with session.post(AI_BASE + "/api/chat", json=body,
                                    timeout=aiohttp.ClientTimeout(total=AI_TIMEOUT)) as r:
                text = await r.text()
                if r.status == 401 and attempt == 1:
                    await _ai_auth(force=True)
                    continue
                if r.status == 404:
                    raise ApiError(f"model `{model}` isn't available — try `{PREFIX}aimodel` to list them.")
                if r.status != 200:
                    raise ApiError(f"HTTP {r.status}: {text[:160]}")
                break
    except asyncio.TimeoutError:
        raise ApiError(f"the AI took longer than {AI_TIMEOUT}s — try a shorter prompt or the fast model.")
    except aiohttp.ClientError as e:
        raise ApiError(f"connection error ({type(e).__name__})")
    try:
        data = json.loads(text)
    except ValueError:
        raise ApiError("got a non-JSON response from the AI gateway.")
    if data.get("error"):
        raise ApiError(str(data["error"])[:200])
    return ((data.get("message") or {}).get("content") or "").strip()


def ai_trim(hist):
    total = sum(len(m["content"]) for m in hist)
    while total > AI_MAX_CHARS and len(hist) > 2:
        total -= len(hist.pop(0)["content"])


def _autoai_system(me):
    """System prompt for auto-answer mode - keeps the AI from committing to anything risky as you."""
    who = getattr(me, "display_name", None) or getattr(me, "name", "the owner")
    base = (
        f"You are an auto-responder replying to Discord messages on behalf of {who}. "
        "Answer the person's question directly, briefly (1-3 sentences), in a casual, friendly tone. "
        "You are an automated assistant, not the real person. "
        "NEVER agree to send money, make or confirm a payment, promise, confirm or finalize a trade or deal, "
        "give out crypto addresses, wallet keys, seed phrases, passwords, or any personal/account info. "
        f"If someone asks for any of those or wants to actually do a deal, tell them {who} will reply in person. "
        "If you don't know something, say so briefly. Do not make up facts."
    )
    if DATA.get("ai_system"):
        base += " Extra style note: " + DATA["ai_system"][:400]
    return base


async def _maybe_autoanswer(message, mode, me):
    """Auto-answer one incoming message with the AI, with cooldowns and loop guards."""
    ch = message.channel
    is_dm = isinstance(ch, discord.DMChannel)
    addressed = is_dm or (me in message.mentions)
    if mode == "mention" and not addressed:
        return
    content = (getattr(message, "clean_content", "") or message.content or "").strip()
    if not content or content.startswith(PREFIX):
        return

    now = time.time()
    if now - AUTOAI_LAST.get(ch.id, 0) < AUTOAI_MIN_GAP:
        return
    if now - AUTOAI_USER_LAST.get((ch.id, message.author.id), 0) < AUTOAI_USER_COOLDOWN:
        return
    AUTOAI_LAST[ch.id] = now                                  # reserve the slot before awaiting
    AUTOAI_USER_LAST[(ch.id, message.author.id)] = now

    model = DATA.get("ai_model") or AI_DEFAULT_MODEL
    messages = [
        {"role": "system", "content": _autoai_system(me)},
        {"role": "user", "content": f"{message.author.display_name} says: {content}"},
    ]
    try:
        async with AI_LOCK:
            reply = await ai_chat(model, messages)
    except ApiError as e:
        print(f"[autoai] AI error: {e}")
        return
    reply = (reply or "").strip()
    if not reply:
        return
    if len(reply) > AUTOAI_MAX_LEN:
        reply = reply[:AUTOAI_MAX_LEN].rsplit(" ", 1)[0] + " …"
    try:
        await message.reply(reply, mention_author=False, nonce=_new_nonce(),
                            allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        print(f"[autoai] reply failed: {e}")


# ---------------------------------------------------------------------------
# Hooks: delete the command message so chats stay clean
# ---------------------------------------------------------------------------
@bot.before_invoke
async def _delete_invoker(ctx):
    try:
        await ctx.message.delete()
    except discord.HTTPException:
        pass


@bot.event
async def on_ready():
    print("=" * 50)
    print(f" Logged in as {bot.user} ({bot.user.id})  [pid {os.getpid()}]")
    print(" If you ever see this banner twice, two copies are running - close one.")
    print(f" Prefix: {PREFIX}   |   type {PREFIX}help in Discord")
    print(f" Saved payments: {', '.join(DATA['payments']) or 'none'}")
    print(f" AFK: {'ON' if DATA['afk'] else 'off'}")
    print("=" * 50)


@bot.event
async def on_message(message):
    me = bot.user
    if me is None:
        return
    if _already_processed(message.id):   # ignore a replayed/duplicate dispatch
        return

    # --- messages YOU sent -------------------------------------------------
    if message.author.id == me.id:
        is_command = message.content.startswith(PREFIX)
        sent_by_bot = message.nonce is not None and str(message.nonce) in BOT_NONCES
        if AUTO_UNAFK and DATA["afk"] and not is_command and not sent_by_bot:
            await _end_afk(message.channel)
        await bot.process_commands(message)
        return

    # --- messages from OTHER people ---------------------------------------
    if message.author.bot:
        return

    # AI auto-answer takes precedence over AFK in a channel it's enabled in
    if message.channel.id in AUTO_AI:
        await _maybe_autoanswer(message, AUTO_AI[message.channel.id], me)
        return

    # AFK auto-reply
    if not DATA["afk"]:
        return
    is_dm = isinstance(message.channel, discord.DMChannel)
    pinged = me in message.mentions
    if not (is_dm or pinged):
        return

    where = "DM" if is_dm else f"#{getattr(message.channel, 'name', '?')} ({getattr(message.guild, 'name', '?')})"
    AFK_PINGS.append(f"**{message.author}** in {where}: {message.content[:80]} — {message.jump_url}")

    now = time.time()
    if now - AFK_LAST_REPLY.get(message.channel.id, 0) < AFK_REPLY_COOLDOWN:
        return
    AFK_LAST_REPLY[message.channel.id] = now
    text = f"👋 Hey, I'm AFK right now — {DATA['afk_message']}\n-# AFK since <t:{int(DATA['afk_since'])}:R>"
    try:
        await message.reply(text, mention_author=False, nonce=_new_nonce())
    except discord.HTTPException as e:
        print(f"[afk] reply failed: {e}")


@bot.event
async def on_message_delete(message):
    if message.author.bot or (not message.content and not message.attachments):
        return
    SNIPES[message.channel.id] = {
        "author": str(message.author),
        "content": message.content,
        "attachments": [a.url for a in message.attachments],
        "time": int(time.time()),
    }


@bot.event
async def on_message_edit(before, after):
    if before.author.bot or before.content == after.content:
        return
    EDIT_SNIPES[before.channel.id] = {
        "author": str(before.author),
        "before": before.content,
        "after": after.content,
        "time": int(time.time()),
    }


@bot.event
async def on_command_error(ctx, error):
    # ".cashapp", ".ltc" ... -> saved payment methods
    if isinstance(error, commands.CommandNotFound):
        name = (ctx.invoked_with or "").lower()
        if name in DATA["payments"]:
            try:
                await ctx.message.delete()
            except discord.HTTPException:
                pass
            await out(ctx.channel, payment_text(name, DATA["payments"][name]))
        return

    name = ctx.command.name if ctx.command else "?"
    if isinstance(error, commands.CommandOnCooldown):
        try:
            await ctx.message.delete()
        except discord.HTTPException:
            pass
        await temp(ctx, f"⏳ Slow down - `{PREFIX}{name}` again in {error.retry_after:.0f}s.", 4)
        return
    if isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument, commands.TooManyArguments)):
        await temp(ctx, f"❌ Usage: {usage(name)}\n-# {HELP.get(name, ('', '', ''))[2]}")
        return
    if isinstance(error, commands.NoPrivateMessage):
        await temp(ctx, "❌ That only works in a server.")
        return
    original = getattr(error, "original", error)
    if isinstance(original, ApiError):
        await temp(ctx, f"❌ Blockchain/price API error: {original}", 12)
        return
    print(f"[error] .{name}: {type(original).__name__}: {original}")
    traceback.print_exception(type(original), original, original.__traceback__)
    await temp(ctx, f"❌ `{type(original).__name__}`: {str(original)[:300]}")


# ============================================================================
# PAYMENT COMMANDS
# ============================================================================
@bot.command(name="setpayment")
async def setpayment(ctx, method: str, *, address: str):
    method = method.lower().lstrip(PREFIX)
    address = address.strip()
    if not re.fullmatch(r"[a-z0-9_]{1,32}", method):
        return await temp(ctx, "❌ Method must be letters/numbers only (ex: `cashapp`).")
    if bot.get_command(method):
        return await temp(ctx, f"❌ `{method}` is already a command name, pick another.")
    if method in ("ltc", "litecoin"):
        a = clean_ltc_address(address)
        if not a:
            return await temp(ctx, f"❌ `{address[:60]}` isn't a valid LTC address.")
        address = a
    old = DATA["payments"].get(method)
    DATA["payments"][method] = address
    save_data()
    await temp(ctx, f"✅ {'Updated' if old else 'Saved'} **{method}** → `{address}`\nUse it with `{PREFIX}{method}`")


@bot.command(name="setltc")
async def setltc(ctx, address: str):
    a = clean_ltc_address(address)
    if not a:
        if address.lower().startswith("ltcmweb"):
            return await temp(ctx, "❌ Use a normal LTC address (L…, M…, ltc1…), MWEB can't be tracked.")
        return await temp(ctx, f"❌ `{address[:60]}` isn't a valid LTC address (should start with L, M, 3 or ltc1).")
    DATA["payments"]["ltc"] = a
    save_data()
    await temp(ctx, f"✅ LTC saved → `{a}`\n-# `{PREFIX}ltc` sends it · `{PREFIX}transactions` / `{PREFIX}balance` / `{PREFIX}watch` use it", 12)


@bot.command(name="payments")
async def payments(ctx):
    if not DATA["payments"]:
        return await temp(ctx, f"No payments saved. Use {usage('setpayment')}")
    lines = ["### 💳 Saved payments"] + [f"`{PREFIX}{m}` → `{a}`" for m, a in DATA["payments"].items()]
    await temp(ctx, "\n".join(lines), 20)


@bot.command(name="delpayment")
async def delpayment(ctx, method: str):
    method = method.lower().lstrip(PREFIX)
    if DATA["payments"].pop(method, None) is None:
        return await temp(ctx, f"❌ No payment called `{method}`.")
    save_data()
    await temp(ctx, f"🗑️ Deleted **{method}**.")


@bot.command(name="allpay")
async def allpay(ctx):
    if not DATA["payments"]:
        return await temp(ctx, f"No payments saved. Use {usage('setpayment')}")
    text = "## 💰 Payment methods\n" + "\n".join(payment_text(m, a) for m, a in DATA["payments"].items())
    await out_long(ctx.channel, text)


@bot.command(name="qr")
async def qr(ctx, method: str = "ltc"):
    method = method.lower().lstrip(PREFIX)
    address = DATA["payments"].get(method)
    if not address:
        return await temp(ctx, f"❌ No saved payment `{method}`. Saved: {', '.join(DATA['payments']) or 'none'}")
    scheme = QR_URI_SCHEMES.get(method)
    data = f"{scheme}:{address}" if scheme else address
    _, icon, pretty = PAYMENT_STYLES.get(method, DEFAULT_PAYMENT_STYLE)
    await out(ctx.channel, f"### {icon} Scan to pay — {pretty or method.capitalize()}\n> `{address}`\n"
                           f"{QR_API.format(urllib.parse.quote(data, safe=''))}")


# ============================================================================
# CRYPTO COMMANDS
# ============================================================================
@bot.command(name="transactions", aliases=["txs", "recent"])
@commands.cooldown(1, 5, commands.BucketType.default)
async def transactions(ctx, address: str = None):
    addr, err = resolve_ltc_address(address)
    if err:
        return await temp(ctx, err)
    msg = await out(ctx.channel, f"🔎 Checking the Litecoin blockchain for `{addr}`…")
    try:
        txs, bal, price = await asyncio.gather(ltc_txs(addr, TX_SHOW), ltc_balance(addr), ltc_usd_price())
    except ApiError as e:
        return await msg.edit(content=f"❌ Couldn't reach the blockchain: {e}", delete_after=12)

    n = len(txs)
    title = "LTC transactions" if n == 0 else (f"Last {n} LTC transactions" if n > 1 else "Last LTC transaction")
    head = (f"## 🪙 {title}\n"
            f"-# [{addr}](<{EXPLORER_ADDR.format(addr)}>)\n"
            f"**Balance:** `{ltc_amount(bal['confirmed'])} LTC`{with_usd(bal['confirmed'], price)}")
    if bal["pending"]:
        head += f" · ⏳ pending `{ltc_amount(bal['pending'], sign=True)} LTC`"
    if not txs:
        return await msg.edit(content=head + "\n\n*No transactions yet.*")

    lines = [head, ""]
    for i, t in enumerate(txs, 1):
        arrow = "🟢 Received" if t["net"] > 0 else ("🔴 Sent" if t["net"] < 0 else "⚪ Self/other")
        when = f"<t:{t['time']}:R>" if t["time"] else "just now"
        lines.append(f"**{i}.** {arrow} **{ltc_amount(t['net'], sign=True)} LTC**{with_usd(t['net'], price)}")
        lines.append(f"> {conf_badge(t['confirmations'])} · {when} · [`{short_id(t['txid'])}`](<{EXPLORER_TX.format(t['txid'])}>)")
    if price:
        lines.append(f"-# 1 LTC = {usd(price)}")
    await msg.edit(content="\n".join(lines)[:2000])


@bot.command(name="balance", aliases=["bal"])
@commands.cooldown(1, 5, commands.BucketType.default)
async def balance(ctx, address: str = None):
    addr, err = resolve_ltc_address(address)
    if err:
        return await temp(ctx, err)
    msg = await out(ctx.channel, "🔎 Checking balance…")
    try:
        bal, price = await asyncio.gather(ltc_balance(addr), ltc_usd_price())
    except ApiError as e:
        return await msg.edit(content=f"❌ Couldn't reach the blockchain: {e}", delete_after=12)
    text = (f"## 💰 LTC Balance\n-# [{addr}](<{EXPLORER_ADDR.format(addr)}>)\n"
            f"### `{ltc_amount(bal['confirmed'])} LTC`{with_usd(bal['confirmed'], price)}\n")
    if bal["pending"]:
        text += f"⏳ Pending: `{ltc_amount(bal['pending'], sign=True)} LTC`{with_usd(bal['pending'], price)}\n"
    text += f"-# {bal['tx_count']:,} transactions" + (f" · 1 LTC = {usd(price)}" if price else "")
    await msg.edit(content=text)


@bot.command(name="tx", aliases=["checktx"])
@commands.cooldown(1, 5, commands.BucketType.default)
async def tx(ctx, txid: str):
    txid = txid.strip().strip("<>").rsplit("/", 1)[-1]   # accept explorer links too
    if not TXID_RE.match(txid):
        return await temp(ctx, "❌ That's not a transaction ID (64 hex characters, or an explorer link).")
    msg = await out(ctx.channel, "🔎 Looking up transaction…")
    try:
        t, price = await asyncio.gather(ltc_tx(txid.lower()), ltc_usd_price())
    except ApiError as e:
        return await msg.edit(content=f"❌ Couldn't find that LTC transaction: {e}", delete_after=12)
    when = f"<t:{t['time']}:f> (<t:{t['time']}:R>)" if t["time"] else "in mempool (not mined yet)"
    lines = [
        f"## 🔗 LTC Transaction",
        f"-# [{txid}](<{EXPLORER_TX.format(txid)}>)",
        f"**Status:** {conf_badge(t['confirmations'])}",
        f"**Time:** {when}",
        f"**Total sent:** `{ltc_amount(t['total_out'])} LTC`{with_usd(t['total_out'], price)}",
    ]
    if t["fee"] is not None:
        lines.append(f"**Fee:** `{ltc_amount(t['fee'])} LTC`")
    lines.append("**Outputs:**")
    for a, v in t["outputs"][:6]:
        lines.append(f"> `{a}` ← **{ltc_amount(v)} LTC**{with_usd(v, price)}")
    if len(t["outputs"]) > 6:
        lines.append(f"> … and {len(t['outputs']) - 6} more")
    await msg.edit(content="\n".join(lines)[:2000])


async def _watch_loop(channel, addr, minutes):
    end = time.time() + minutes * 60
    seen, pending = set(), {}
    errors = 0
    try:
        for t in await ltc_txs(addr, 25):
            seen.add(t["txid"])
            if t["net"] > 0 and t["confirmations"] == 0:
                pending[t["txid"]] = t       # was already unconfirmed when we started
        while time.time() < end:
            await asyncio.sleep(WATCH_INTERVAL)
            try:
                txs = await ltc_txs(addr, 10)
                errors = 0
            except ApiError as e:
                errors += 1
                if errors == 5:
                    await out(channel, f"⚠️ Watch: blockchain API keeps failing ({e}), still trying…", delete_after=30)
                continue
            price = await ltc_usd_price()
            for t in reversed(txs):     # oldest first
                if t["txid"] not in seen:
                    seen.add(t["txid"])
                    if t["net"] <= 0:
                        continue
                    status = conf_badge(t["confirmations"])
                    await out(channel, f"## 💸 Payment received!\n"
                                       f"**{ltc_amount(t['net'], sign=True)} LTC**{with_usd(t['net'], price)} · {status}\n"
                                       f"-# [{short_id(t['txid'])}](<{EXPLORER_TX.format(t['txid'])}>) → `{addr}`")
                    if t["confirmations"] == 0:
                        pending[t["txid"]] = t
                elif t["txid"] in pending and t["confirmations"] > 0:
                    p = pending.pop(t["txid"])
                    await out(channel, f"✅ **Confirmed:** {ltc_amount(p['net'], sign=True)} LTC"
                                       f"{with_usd(p['net'], price)} · {conf_badge(t['confirmations'])}\n"
                                       f"-# [{short_id(t['txid'])}](<{EXPLORER_TX.format(t['txid'])}>)")
        await out(channel, f"👀 Stopped watching `{addr}` ({minutes} min ended).", delete_after=30)
    except asyncio.CancelledError:
        pass
    except Exception as e:   # never die silently
        print(f"[watch] crashed: {e}")
        traceback.print_exc()
        try:
            await out(channel, f"❌ Watch stopped: {type(e).__name__}: {e}", delete_after=30)
        except discord.HTTPException:
            pass
    finally:
        if WATCHES.get(channel.id, (None,))[0] is asyncio.current_task():
            WATCHES.pop(channel.id, None)


@bot.command(name="watch")
async def watch(ctx, *args: str):
    address, minutes = None, WATCH_DEFAULT_MIN
    for a in args:
        if a.isdigit():
            minutes = int(a)
        else:
            address = a
    if not 1 <= minutes <= WATCH_MAX_MIN:
        return await temp(ctx, f"❌ Minutes must be 1-{WATCH_MAX_MIN}.")
    addr, err = resolve_ltc_address(address)
    if err:
        return await temp(ctx, err)
    old = WATCHES.pop(ctx.channel.id, None)
    if old:
        old[0].cancel()
    task = asyncio.create_task(_watch_loop(ctx.channel, addr, minutes))
    WATCHES[ctx.channel.id] = (task, addr)
    await out(ctx.channel, f"👀 **Watching for LTC payments** for {minutes} min\n-# `{addr}` · checks every "
                           f"{WATCH_INTERVAL}s · `{PREFIX}unwatch` to stop")


@bot.command(name="unwatch")
async def unwatch(ctx):
    old = WATCHES.pop(ctx.channel.id, None)
    if not old:
        return await temp(ctx, "Not watching anything in this channel.")
    old[0].cancel()
    await temp(ctx, f"🛑 Stopped watching `{old[1]}`.")


@bot.command(name="price", aliases=["p"])
@commands.cooldown(1, 3, commands.BucketType.default)
async def price(ctx, *coins: str):
    coins = coins or ("ltc",)
    ids = [coin_id(c) for c in coins[:6]]
    data = await prices(ids, ("usd", "eur", "gbp"))
    lines = []
    for c, cid in zip(coins, ids):
        d = data.get(cid)
        if not d or "usd" not in d:
            lines.append(f"❓ `{c}` not found (use a symbol like `ltc` or a CoinGecko id)")
            continue
        ch = d.get("usd_24h_change")
        trend = "📈" if (ch or 0) >= 0 else "📉"
        change = f"  {'🟢 +' if ch >= 0 else '🔴 '}{ch:.2f}% (24h)" if ch is not None else ""
        def money(sym, v):
            return f"{sym}{v:,.2f}" if v >= 1 else f"{sym}{v:,.6f}"
        lines.append(f"### {trend} {COIN_NAMES.get(cid, c.upper())}  **{money('$', d['usd'])}**{change}\n"
                     f"-# {money('€', d.get('eur', 0))} · {money('£', d.get('gbp', 0))}")
    await out(ctx.channel, "\n".join(lines)[:2000])


@bot.command(name="convert", aliases=["conv"])
@commands.cooldown(1, 3, commands.BucketType.default)
async def convert(ctx, amount: str, frm: str, to: str):
    try:
        value = float(amount.replace(",", "").lstrip("$€£"))
    except ValueError:
        return await temp(ctx, f"❌ Usage: {usage('convert')}")
    frm, to = frm.lower(), to.lower()
    cryptos = [coin_id(x) for x in (frm, to) if x not in FIATS]
    fiats = sorted({x for x in (frm, to) if x in FIATS} | {"usd"})
    data = await prices(cryptos + ["bitcoin"], fiats)

    def usd_value(sym):        # price of 1 unit of sym in USD
        if sym == "usd":
            return 1.0
        if sym in FIATS:       # fiat -> USD through BTC cross rate
            return data["bitcoin"]["usd"] / data["bitcoin"][sym]
        d = data.get(coin_id(sym))
        if not d or "usd" not in d:
            raise ApiError(f"unknown coin `{sym}`")
        return d["usd"]

    result = value * usd_value(frm) / usd_value(to)

    def fmt(v, sym):
        if sym in FIATS:
            return f"{FIATS[sym]}{v:,.2f} {sym.upper()}"
        return f"{v:,.8f}".rstrip("0").rstrip(".") + f" {sym.upper()}"
    await out(ctx.channel, f"💱 **{fmt(value, frm)}** = **{fmt(result, to)}**\n"
                           f"-# 1 {frm.upper()} = {fmt(usd_value(frm) / usd_value(to), to)} · live rates")


# ============================================================================
# AI COMMANDS
# ============================================================================
@bot.command(name="ai", aliases=["ask", "gpt"])
@commands.cooldown(1, 3, commands.BucketType.default)
async def ai(ctx, *, prompt: str):
    model = DATA.get("ai_model") or AI_DEFAULT_MODEL
    hist = AI_HISTORY.setdefault(ctx.channel.id, [])
    messages = []
    if DATA.get("ai_system"):
        messages.append({"role": "system", "content": DATA["ai_system"]})
    messages += hist + [{"role": "user", "content": prompt}]

    thinking = await out(ctx.channel, f"🤖 *{model} is thinking…*")
    async with AI_LOCK:                       # the gateway runs one model at a time
        try:
            reply = await ai_chat(model, messages)
        except ApiError as e:
            return await thinking.edit(content=f"❌ AI error: {e}", delete_after=15)
    if not reply:
        return await thinking.edit(content="❌ The AI returned an empty reply.", delete_after=10)

    hist.append({"role": "user", "content": prompt})
    hist.append({"role": "assistant", "content": reply})
    ai_trim(hist)

    if len(reply) <= 1990:
        await thinking.edit(content=reply)
    else:                                     # too long for one message
        await thinking.delete()
        await out_long(ctx.channel, reply)


@bot.command(name="aimodel", aliases=["aimodels"])
async def aimodel(ctx, name: str = None):
    try:
        models = await ai_models()
    except ApiError as e:
        return await temp(ctx, f"❌ Couldn't reach the AI gateway: {e}", 15)
    if not models:
        return await temp(ctx, "❌ The AI gateway has no models pulled.")
    current = DATA.get("ai_model") or AI_DEFAULT_MODEL
    if not name:
        lines = ["### 🤖 AI models"]
        for m in models:
            tag = " ⚡ fast" if m == "llama3.2:3b" else (" 🧠 smart" if m == "qwen2.5:7b" else "")
            lines.append(f"{'✅' if m == current else '•'} `{m}`{tag}")
        lines.append(f"-# `{PREFIX}aimodel <name>` to switch · now using `{current}`")
        return await temp(ctx, "\n".join(lines), 25)
    name = name.lower()
    match = next((m for m in models if m.lower() == name or m.split(":")[0].lower() == name or name in m.lower()), None)
    if not match:
        return await temp(ctx, f"❌ No model `{name}`. Available: {', '.join(f'`{m}`' for m in models)}")
    DATA["ai_model"] = match
    save_data()
    await temp(ctx, f"✅ AI model set to `{match}`.")


@bot.command(name="autoai", aliases=["autoanswer"])
async def autoai(ctx, mode: str = None):
    ch = ctx.channel
    model = DATA.get("ai_model") or AI_DEFAULT_MODEL
    if mode is None:
        cur = AUTO_AI.get(ch.id)
        active = len(AUTO_AI)
        return await temp(ctx, f"🤖 Auto-answer here: **{cur or 'off'}** · active in {active} channel(s)\n"
                               f"-# `{PREFIX}autoai on` = reply when pinged/DMed · `{PREFIX}autoai all` = every message · "
                               f"`{PREFIX}autoai off`", 20)
    mode = mode.lower()
    if mode in ("off", "stop", "0", "false", "no"):
        AUTO_AI.pop(ch.id, None)
        return await temp(ctx, "🛑 Auto-answer **OFF** for this channel.")
    if mode in ("on", "mention", "mentions", "ping", "pings"):
        AUTO_AI[ch.id] = "mention"
        return await temp(ctx, f"✅ Auto-answer **ON** — the AI replies as you when someone **pings or DMs you** here "
                               f"(model `{model}`).\n-# It won't confirm trades/payments or share addresses. "
                               f"`{PREFIX}autoai all` = answer everyone · `{PREFIX}autoai off` = stop", 25)
    if mode in ("all", "everything", "everyone"):
        AUTO_AI[ch.id] = "all"
        return await temp(ctx, f"✅ Auto-answer **ON (ALL messages)** here (model `{model}`).\n"
                               f"⚠️ This replies to **every** person's message in this channel. "
                               f"`{PREFIX}autoai off` to stop.", 25)
    await temp(ctx, f"❌ Use `{PREFIX}autoai on`, `{PREFIX}autoai all`, or `{PREFIX}autoai off`.")


@bot.command(name="aireset", aliases=["aiclear"])
async def aireset(ctx):
    had = AI_HISTORY.pop(ctx.channel.id, None)
    await temp(ctx, "🧹 Cleared the AI's memory for this channel." if had else "Nothing to clear here.")


@bot.command(name="setaiprompt", aliases=["aiprompt"])
async def setaiprompt(ctx, *, text: str):
    if text.strip().lower() in ("off", "none", "clear", "reset"):
        DATA["ai_system"] = ""
        save_data()
        return await temp(ctx, "✅ AI persona cleared.")
    DATA["ai_system"] = text.strip()
    save_data()
    await temp(ctx, f"✅ AI persona set:\n> {text.strip()[:300]}")


# ============================================================================
# AFK COMMANDS
# ============================================================================
async def _end_afk(channel):
    DATA["afk"] = False
    save_data()
    gone = fmt_duration(time.time() - DATA["afk_since"])
    pings = AFK_PINGS[:]
    AFK_PINGS.clear()
    AFK_LAST_REPLY.clear()
    head = f"👋 Welcome back! You were AFK for **{gone}**"
    if pings:
        body = f"{head} — **{len(pings)}** ping(s)/DM(s):\n" + "\n".join(pings[-10:])
    else:
        body = f"{head} — nobody pinged you."
    print(body)
    await out_long(channel, body, delete_after=20 if pings else 6)


@bot.command(name="setafkmessage", aliases=["setafk"])
async def setafkmessage(ctx, *, message: str):
    DATA["afk_message"] = message.strip()
    save_data()
    await temp(ctx, f"✅ AFK message set. People will see:\n> 👋 Hey, I'm AFK right now — {DATA['afk_message']}")


@bot.command(name="afk")
async def afk(ctx, *, message: str = None):
    if message:
        DATA["afk_message"] = message.strip()
    DATA["afk"] = True
    DATA["afk_since"] = time.time()
    save_data()
    AFK_PINGS.clear()
    AFK_LAST_REPLY.clear()
    await temp(ctx, f"💤 You're now AFK — {DATA['afk_message']}\n-# Type any normal message or `{PREFIX}unafk` to come back.")


@bot.command(name="unafk", aliases=["back"])
async def unafk(ctx):
    if not DATA["afk"]:
        return await temp(ctx, "You aren't AFK.")
    await _end_afk(ctx.channel)


# ============================================================================
# UTILITY COMMANDS
# ============================================================================
@bot.command(name="help", aliases=["h", "commands", "cmds"])
async def help_cmd(ctx, command: str = None):
    if command:
        command = command.lower().lstrip(PREFIX)
        if command in DATA["payments"]:
            return await temp(ctx, f"`{PREFIX}{command}` sends your saved {command}: `{DATA['payments'][command]}`", 20)
        cmd = bot.get_command(command)
        key = cmd.name if cmd else command
        entry = HELP.get(key)
        if not entry:
            return await temp(ctx, f"❌ No command `{command}`. Type `{PREFIX}help`.")
        aliases = f"\n**Aliases:** {', '.join(PREFIX + a for a in cmd.aliases)}" if cmd and cmd.aliases else ""
        return await temp(ctx, f"**{entry[0]} › {PREFIX}{key}**\n**Usage:** `{PREFIX}{entry[1]}`\n{entry[2]}{aliases}", 30)

    lines = [f"## ⚡ Selfbot — `{PREFIX}help <command>` for details"]
    for cat in CATEGORY_ORDER:
        lines.append(f"### {cat}")
        for name, (c, use, desc) in HELP.items():
            if c == cat:
                lines.append(f"`{PREFIX}{use}` — {desc}")
    if DATA["payments"]:
        lines.append("### ⭐ Your payment commands\n" + " ".join(f"`{PREFIX}{m}`" for m in DATA["payments"]))
    lines.append(f"-# Deletes itself in {HELP_DELETE_AFTER}s")
    await out_long(ctx.channel, "\n".join(lines), delete_after=HELP_DELETE_AFTER)


@bot.command(name="ping")
async def ping(ctx):
    t0 = time.perf_counter()
    msg = await out(ctx.channel, "🏓 Pinging...")
    rest = (time.perf_counter() - t0) * 1000
    await msg.edit(content=f"🏓 Pong! Gateway `{bot.latency * 1000:.0f}ms` · API `{rest:.0f}ms`", delete_after=TEMP_DELETE_AFTER)


@bot.command(name="uptime")
async def uptime(ctx):
    await temp(ctx, f"⏱️ Up for **{fmt_duration(time.time() - START_TIME)}** (since <t:{int(START_TIME)}:f>)")


@bot.command(name="purge", aliases=["clear"])
async def purge(ctx, amount: int):
    if amount < 1:
        return await temp(ctx, "❌ Amount must be at least 1.")
    amount = min(amount, PURGE_MAX)
    deleted = 0
    async for m in ctx.channel.history(limit=min(amount * 10, 1000)):
        if m.author.id != bot.user.id or m.id == ctx.message.id:
            continue
        try:
            await m.delete()
            deleted += 1
            await asyncio.sleep(0.8)   # stay under rate limits
        except discord.HTTPException:
            pass
        if deleted >= amount:
            break
    await temp(ctx, f"🧹 Deleted **{deleted}** message(s).", 4)


@bot.command(name="snipe")
async def snipe(ctx):
    s = SNIPES.get(ctx.channel.id)
    if not s:
        return await temp(ctx, "Nothing to snipe here.")
    files = ("\n" + "\n".join(s["attachments"])) if s["attachments"] else ""
    await temp(ctx, f"🎯 **{s['author']}** deleted <t:{s['time']}:R>:\n> {s['content'] or '*(no text)*'}{files}", 30)


@bot.command(name="editsnipe", aliases=["esnipe"])
async def editsnipe(ctx):
    s = EDIT_SNIPES.get(ctx.channel.id)
    if not s:
        return await temp(ctx, "No edits to snipe here.")
    await temp(ctx, f"✏️ **{s['author']}** edited <t:{s['time']}:R>:\n**Before:** {s['before'][:800]}\n**After:** {s['after'][:800]}", 30)


@bot.command(name="userinfo", aliases=["ui", "whois"])
async def userinfo(ctx, user: discord.User = None):
    user = user or ctx.author
    member = ctx.guild.get_member(user.id) if ctx.guild else None
    created = int(user.created_at.timestamp())
    age_days = (time.time() - created) / 86400
    warn = " ⚠️ **NEW ACCOUNT**" if age_days < 30 else ""
    lines = [
        f"### 👤 {user}" + (f" ({user.display_name})" if user.display_name != user.name else ""),
        f"**ID:** `{user.id}`",
        f"**Created:** <t:{created}:D> (<t:{created}:R>){warn}",
    ]
    if user.bot:
        lines.append("**Bot account**")
    if member and member.joined_at:
        joined = int(member.joined_at.timestamp())
        lines.append(f"**Joined server:** <t:{joined}:D> (<t:{joined}:R>)")
        roles = [r.mention for r in reversed(member.roles) if not r.is_default()]
        if roles:
            lines.append(f"**Roles ({len(roles)}):** " + " ".join(roles[:15]) + (" …" if len(roles) > 15 else ""))
    lines.append(f"-# [Avatar](<{user.display_avatar.url}>)")
    await out(ctx.channel, "\n".join(lines), allowed_mentions=discord.AllowedMentions.none(), delete_after=60)


@bot.command(name="avatar", aliases=["av", "pfp"])
async def avatar(ctx, user: discord.User = None):
    user = user or ctx.author
    await out(ctx.channel, f"🖼️ **{user}**'s avatar:\n{user.display_avatar.with_size(1024).url}")


@bot.command(name="serverinfo", aliases=["si"])
@commands.guild_only()
async def serverinfo(ctx):
    g = ctx.guild
    count = g.member_count or g.approximate_member_count or "?"
    created = int(g.created_at.timestamp())
    lines = [
        f"### 🏠 {g.name}",
        f"**ID:** `{g.id}` · **Owner ID:** `{g.owner_id}`",
        f"**Members:** {count} · **Channels:** {len(g.channels)} · **Roles:** {len(g.roles)}",
        f"**Boosts:** {g.premium_subscription_count or 0} (tier {g.premium_tier})",
        f"**Created:** <t:{created}:D> (<t:{created}:R>)",
    ]
    if g.icon:
        lines.append(f"-# [Icon](<{g.icon.url}>)")
    await temp(ctx, "\n".join(lines), 60)


STATUS_MAP = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
    "offline": discord.Status.invisible,
}


def _current_custom_activity():
    for act in getattr(bot, "activities", ()) or ():
        if isinstance(act, discord.CustomActivity):
            return act
    return None


def _current_status():
    st = getattr(bot, "status", None)
    return st if isinstance(st, discord.Status) else discord.Status.online


@bot.command(name="status")
async def status(ctx, new_status: str):
    st = STATUS_MAP.get(new_status.lower())
    if st is None:
        return await temp(ctx, f"❌ Usage: {usage('status')}")
    await bot.change_presence(status=st, activity=_current_custom_activity())
    await temp(ctx, f"✅ Status set to **{st.name}**.")


@bot.command(name="customstatus", aliases=["cs"])
async def customstatus(ctx, *, text: str):
    await bot.change_presence(status=_current_status(), activity=discord.CustomActivity(name=text[:128]))
    await temp(ctx, f"✅ Custom status set: *{text[:128]}*")


@bot.command(name="clearstatus")
async def clearstatus(ctx):
    await bot.change_presence(status=_current_status(), activity=None)
    await temp(ctx, "✅ Custom status cleared.")


# --- safe calculator (no eval) --------------------------------------------
_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil,
          "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "log10": math.log10}
_CONSTS = {"pi": math.pi, "e": math.e}


def safe_calc(expr):
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name) and node.id in _CONSTS:
            return _CONSTS[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e6):
                raise ValueError("number too big")
            return _BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS
                and not node.keywords and len(node.args) <= 2):
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError("unsupported expression")
    expr = expr.replace("^", "**").replace("x", "*").replace("×", "*").replace("÷", "/").replace(",", "")
    return ev(ast.parse(expr, mode="eval"))


@bot.command(name="calc", aliases=["math"])
async def calc(ctx, *, expression: str):
    try:
        result = safe_calc(expression)
    except ZeroDivisionError:
        return await temp(ctx, "❌ Can't divide by zero.")
    except (ValueError, SyntaxError, TypeError, OverflowError) as e:
        return await temp(ctx, f"❌ Bad expression: {e}")
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    shown = f"{result:,}" if isinstance(result, int) else f"{result:.10g}"
    await out(ctx.channel, f"🧮 `{expression}` = **{shown}**")


@bot.command(name="remind", aliases=["reminder"])
async def remind(ctx, when: str, *, text: str):
    seconds = parse_duration(when)
    if not seconds or seconds > 7 * 86400:
        return await temp(ctx, "❌ Time like `30s`, `10m`, `2h`, `1d` (max 7d).")
    due = int(time.time() + seconds)
    await temp(ctx, f"⏰ Reminder set for <t:{due}:R>: {text}")

    async def fire():
        try:
            await asyncio.sleep(seconds)
            await out(ctx.channel, f"⏰ **Reminder:** {text}")
        except asyncio.CancelledError:
            pass
        except discord.HTTPException as e:
            print(f"[remind] failed: {e}")
    task = asyncio.create_task(fire())
    REMINDERS.add(task)
    task.add_done_callback(REMINDERS.discard)


@bot.command(name="timestamp", aliases=["ts"])
async def timestamp(ctx, when: str = None):
    offset = 0
    if when:
        offset = parse_duration(when)
        if offset is None:
            return await temp(ctx, f"❌ Usage: {usage('timestamp')} (ex: `2h`, `30m`)")
    t = int(time.time() + offset)
    await out(ctx.channel, f"🕒 <t:{t}:F> (<t:{t}:R>)\n-# `<t:{t}:F>` · `<t:{t}:R>`")


@bot.command(name="note")
async def note(ctx, *, text: str):
    DATA["notes"].append({"text": text, "time": int(time.time())})
    save_data()
    await temp(ctx, f"📝 Saved note #{len(DATA['notes'])}.")


@bot.command(name="notes")
async def notes(ctx):
    if not DATA["notes"]:
        return await temp(ctx, f"No notes. Use {usage('note')}")
    lines = ["### 📝 Your notes"] + [f"**{i}.** {n['text']} — <t:{n['time']}:R>" for i, n in enumerate(DATA["notes"], 1)]
    await out_long(ctx.channel, "\n".join(lines), delete_after=30)


@bot.command(name="delnote")
async def delnote(ctx, number: int):
    if not 1 <= number <= len(DATA["notes"]):
        return await temp(ctx, f"❌ No note #{number}.")
    DATA["notes"].pop(number - 1)
    save_data()
    await temp(ctx, f"🗑️ Deleted note #{number}.")


# ============================================================================
# RUN
# ============================================================================
_LOCK_HANDLE = None   # kept open for the whole process so the OS holds the lock


def acquire_single_instance_lock():
    """Stop a SECOND copy of the bot from running (that makes every command fire twice).
    The lock is released automatically by the OS when this process exits, even on a crash,
    so a leftover lock file never blocks a fresh start."""
    global _LOCK_HANDLE
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "selfbot.lock")
    try:
        f = open(path, "a+")
    except OSError:
        return True   # can't make a lock file; don't block startup
    try:
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
    except OSError:
        pass
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False   # another copy already holds the lock
    except Exception:
        f.close()
        return True    # locking not supported here; don't block
    _LOCK_HANDLE = f
    return True


if __name__ == "__main__":
    if not TOKEN or TOKEN == "PASTE_YOUR_TOKEN_HERE":
        _fatal("Put your token in TOKEN at the top of selfbot.py")
    if not acquire_single_instance_lock():
        _fatal("Another copy of the selfbot is already running on this computer.\n"
               "That is what makes every command fire twice. Close the other one first:\n"
               "  • close every other black terminal window running this bot, then start ONE copy\n"
               "  • if it is set to run on startup or as a task, don't also start it by hand")
    missing = [c.name for c in bot.commands if c.name not in HELP]
    if missing:
        print(f"[!] commands without help text: {missing}")
    try:
        bot.run(TOKEN)
    except discord.LoginFailure:
        _fatal("Login failed - token is invalid or was reset (changing your password resets it).\n"
               "Get a new token and paste it into TOKEN at the top of selfbot.py.")
    except KeyboardInterrupt:
        pass
    except Exception:
        traceback.print_exc()
        _fatal("Crashed - copy everything above this line and send it to me.")
