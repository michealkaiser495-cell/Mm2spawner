# -*- coding: utf-8 -*-
"""
mc1h selfbot - single file.

Install:   pip install -U discord.py-self
Run:       python selfbot.py

Prefix is "." - type .help in any chat to see every command.
Only YOUR messages trigger commands. Data is saved to selfbot_data.json
next to this file.

WARNING: automating a user account is against Discord ToS and can get the
account banned. Never share this file - it contains your token.
"""

import ast
import asyncio
import json
import math
import operator
import os
import random
import re
import sys
import time
import traceback
from datetime import datetime, timezone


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

import discord  # noqa: E402
from discord.ext import commands  # noqa: E402

# ============================================================================
# CONFIG
# ============================================================================
TOKEN = "PASTE_YOUR_TOKEN_HERE"   # your Discord account token - never commit/share it
PREFIX = "."
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "selfbot_data.json")

AFK_REPLY_COOLDOWN = 60      # seconds between AFK auto-replies in the same channel
AUTO_UNAFK = True            # typing a normal (non-command) message turns AFK off
HELP_DELETE_AFTER = 60       # .help output deletes itself after this many seconds
TEMP_DELETE_AFTER = 8        # short confirmations delete themselves after this
PURGE_MAX = 100              # max messages .purge can delete at once
MSG_LIMIT = 1900             # Discord limit is 2000, keep some margin

DEFAULT_AFK_MESSAGE = "I'll get back to you soon."

# Emoji used when sending a payment method (.cashapp, .paypal, ...)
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

# ============================================================================
# DATA (saved to disk)
# ============================================================================
DEFAULT_DATA = {
    "payments": {},            # method -> address
    "afk": False,
    "afk_since": 0,
    "afk_message": DEFAULT_AFK_MESSAGE,
    "notes": [],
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
AFK_LAST_REPLY = {}         # channel_id -> last auto-reply time
AFK_PINGS = []              # who pinged/DMed you while AFK
SNIPES = {}                 # channel_id -> last deleted message info
EDIT_SNIPES = {}            # channel_id -> last edited message info
REMINDERS = set()           # running reminder tasks

# ============================================================================
# HELP TEXT - one place, used by .help and by error messages
# category, usage, description
# ============================================================================
HELP = {
    # Payments
    "setpayment":    ("💳 Payments", "setpayment <method> <address>", "Save a payment method. Ex: `.setpayment cashapp $eeuru`"),
    "<method>":      ("💳 Payments", "<method>", "Send a saved payment with emoji. Ex: `.cashapp` (deletes your command)"),
    "payments":      ("💳 Payments", "payments", "List all saved payment methods"),
    "delpayment":    ("💳 Payments", "delpayment <method>", "Delete a saved payment method"),
    "allpay":        ("💳 Payments", "allpay", "Send ALL your payment methods in one message"),
    # AFK
    "setafkmessage": ("💤 AFK", "setafkmessage <message>", "Set your AFK message. Replies look like: `Hey, I'm AFK right now - <message>`"),
    "afk":           ("💤 AFK", "afk [message]", "Go AFK. Auto-replies to DMs and pings. Optional message overrides the saved one"),
    "unafk":         ("💤 AFK", "unafk", "Stop being AFK and see who pinged you"),
    # Utility
    "help":          ("🛠️ Utility", "help [command]", "Show all commands, or details for one"),
    "ping":          ("🛠️ Utility", "ping", "Show gateway latency"),
    "uptime":        ("🛠️ Utility", "uptime", "How long the selfbot has been running"),
    "purge":         ("🛠️ Utility", "purge <amount>", f"Delete your last <amount> messages in this channel (max {PURGE_MAX})"),
    "snipe":         ("🛠️ Utility", "snipe", "Show the last deleted message in this channel"),
    "editsnipe":     ("🛠️ Utility", "editsnipe", "Show the last edited message (before/after) in this channel"),
    "userinfo":      ("🛠️ Utility", "userinfo [@user]", "Info about a user (ID, creation date, join date)"),
    "serverinfo":    ("🛠️ Utility", "serverinfo", "Info about the current server"),
    "avatar":        ("🛠️ Utility", "avatar [@user]", "Get someone's avatar link"),
    "status":        ("🛠️ Utility", "status <online|idle|dnd|invisible>", "Change your online status"),
    "customstatus":  ("🛠️ Utility", "customstatus <text>", "Set your custom status text"),
    "clearstatus":   ("🛠️ Utility", "clearstatus", "Remove your custom status"),
    "calc":          ("🛠️ Utility", "calc <expression>", "Calculator. Ex: `.calc (25*4)/3 + 2**3`"),
    "remind":        ("🛠️ Utility", "remind <time> <text>", "Reminder in this channel. Time like 30s, 10m, 2h, 1d. Ex: `.remind 10m check trade`"),
    "timestamp":     ("🛠️ Utility", "timestamp [time]", "Make a Discord timestamp. Ex: `.timestamp 2h` -> shows live countdown"),
    "note":          ("🛠️ Utility", "note <text>", "Save a private note"),
    "notes":         ("🛠️ Utility", "notes", "Show your saved notes (auto-deletes)"),
    "delnote":       ("🛠️ Utility", "delnote <number>", "Delete a note by its number"),
    # Fun
    "choose":        ("🎲 Fun", "choose <a> | <b> | <c>", "Pick one option at random"),
    "coinflip":      ("🎲 Fun", "coinflip", "Flip a coin"),
    "roll":          ("🎲 Fun", "roll [NdM]", "Roll dice. Ex: `.roll`, `.roll 2d20`"),
    "8ball":         ("🎲 Fun", "8ball <question>", "Ask the magic 8 ball"),
    "mock":          ("🎲 Fun", "mock <text>", "sEnD tExT lIkE tHiS"),
    "reverse":       ("🎲 Fun", "reverse <text>", "txet esrever"),
    "shrug":         ("🎲 Fun", "shrug [text]", "Send text with a shrug ¯\\\\\\_(ツ)\\_/¯"),
    "lenny":         ("🎲 Fun", "lenny", "( ͡° ͜ʖ ͡°)"),
}
CATEGORY_ORDER = ["💳 Payments", "💤 AFK", "🛠️ Utility", "🎲 Fun"]

# ============================================================================
# BOT
# ============================================================================
bot = commands.Bot(command_prefix=PREFIX, self_bot=True, help_command=None, case_insensitive=True)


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
    return f"{heart}{icon} **{name}** {icon}{heart}\n> ➜ `{address}`"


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
    print(f" Logged in as {bot.user} ({bot.user.id})")
    print(f" Prefix: {PREFIX}   |   type {PREFIX}help in Discord")
    print(f" Saved payments: {', '.join(DATA['payments']) or 'none'}")
    print(f" AFK: {'ON' if DATA['afk'] else 'off'}")
    print("=" * 50)


@bot.event
async def on_message(message):
    me = bot.user
    if me is None:
        return

    # --- messages YOU sent -------------------------------------------------
    if message.author.id == me.id:
        is_command = message.content.startswith(PREFIX)
        sent_by_bot = message.nonce is not None and str(message.nonce) in BOT_NONCES
        if AUTO_UNAFK and DATA["afk"] and not is_command and not sent_by_bot:
            await _end_afk(message.channel, auto=True)
        await bot.process_commands(message)
        return

    # --- messages from OTHER people: AFK auto-reply ------------------------
    if not DATA["afk"] or message.author.bot:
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
    # ".cashapp", ".paypal" ... -> saved payment methods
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
    if isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument, commands.TooManyArguments)):
        await temp(ctx, f"❌ Usage: {usage(name)}\n-# {HELP.get(name, ('', '', ''))[2]}")
        return
    if isinstance(error, commands.NoPrivateMessage):
        await temp(ctx, "❌ That only works in a server.")
        return
    original = getattr(error, "original", error)
    print(f"[error] .{name}: {type(original).__name__}: {original}")
    await temp(ctx, f"❌ `{type(original).__name__}`: {str(original)[:300]}")


# ============================================================================
# PAYMENT COMMANDS
# ============================================================================
@bot.command(name="setpayment")
async def setpayment(ctx, method: str, *, address: str):
    method = method.lower().lstrip(PREFIX)
    if not re.fullmatch(r"[a-z0-9_]{1,32}", method):
        return await temp(ctx, "❌ Method must be letters/numbers only (ex: `cashapp`).")
    if bot.get_command(method):
        return await temp(ctx, f"❌ `{method}` is already a command name, pick another.")
    old = DATA["payments"].get(method)
    DATA["payments"][method] = address.strip()
    save_data()
    verb = "Updated" if old else "Saved"
    await temp(ctx, f"✅ {verb} **{method}** → `{address.strip()}`\nUse it with `{PREFIX}{method}`")


@bot.command(name="payments")
async def payments(ctx):
    if not DATA["payments"]:
        return await temp(ctx, f"No payments saved. Use {usage('setpayment')}")
    lines = ["💳 **Saved payments**"]
    for m, a in DATA["payments"].items():
        lines.append(f"`{PREFIX}{m}` → `{a}`")
    await temp(ctx, "\n".join(lines), 20)


@bot.command(name="delpayment")
async def delpayment(ctx, method: str):
    method = method.lower()
    if DATA["payments"].pop(method, None) is None:
        return await temp(ctx, f"❌ No payment called `{method}`.")
    save_data()
    await temp(ctx, f"🗑️ Deleted **{method}**.")


@bot.command(name="allpay")
async def allpay(ctx):
    if not DATA["payments"]:
        return await temp(ctx, f"No payments saved. Use {usage('setpayment')}")
    text = "💰 **Payment methods** 💰\n\n" + "\n\n".join(payment_text(m, a) for m, a in DATA["payments"].items())
    await out_long(ctx.channel, text)


# ============================================================================
# AFK COMMANDS
# ============================================================================
async def _end_afk(channel, auto=False):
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

    lines = [f"📖 **Selfbot Commands** — prefix `{PREFIX}` — `{PREFIX}help <command>` for details"]
    for cat in CATEGORY_ORDER:
        lines.append(f"\n__**{cat}**__")
        for name, (c, use, desc) in HELP.items():
            if c == cat:
                lines.append(f"`{PREFIX}{use}` — {desc}")
    if DATA["payments"]:
        lines.append(f"\n💳 **Your payment commands:** " + ", ".join(f"`{PREFIX}{m}`" for m in DATA["payments"]))
    lines.append(f"\n-# This message deletes itself in {HELP_DELETE_AFTER}s.")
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
    lines = [
        f"👤 **{user}**" + (f" ({user.display_name})" if user.display_name != user.name else ""),
        f"**ID:** `{user.id}`",
        f"**Created:** <t:{int(user.created_at.timestamp())}:D> (<t:{int(user.created_at.timestamp())}:R>)",
        f"**Bot:** {'yes' if user.bot else 'no'}",
    ]
    if member and member.joined_at:
        lines.append(f"**Joined server:** <t:{int(member.joined_at.timestamp())}:D> (<t:{int(member.joined_at.timestamp())}:R>)")
        roles = [r.mention for r in reversed(member.roles) if not r.is_default()]
        if roles:
            lines.append(f"**Roles ({len(roles)}):** " + " ".join(roles[:15]) + (" …" if len(roles) > 15 else ""))
    lines.append(f"**Avatar:** <{user.display_avatar.url}>")
    await out(ctx.channel, "\n".join(lines), allowed_mentions=discord.AllowedMentions.none(), delete_after=60)


@bot.command(name="serverinfo", aliases=["si"])
@commands.guild_only()
async def serverinfo(ctx):
    g = ctx.guild
    count = g.member_count or g.approximate_member_count or "?"
    lines = [
        f"🏠 **{g.name}**",
        f"**ID:** `{g.id}`",
        f"**Owner ID:** `{g.owner_id}`",
        f"**Members:** {count}",
        f"**Channels:** {len(g.channels)} · **Roles:** {len(g.roles)} · **Emojis:** {len(g.emojis)}",
        f"**Boosts:** {g.premium_subscription_count or 0} (tier {g.premium_tier})",
        f"**Created:** <t:{int(g.created_at.timestamp())}:D> (<t:{int(g.created_at.timestamp())}:R>)",
    ]
    if g.icon:
        lines.append(f"**Icon:** <{g.icon.url}>")
    await temp(ctx, "\n".join(lines), 60)


@bot.command(name="avatar", aliases=["av", "pfp"])
async def avatar(ctx, user: discord.User = None):
    user = user or ctx.author
    await out(ctx.channel, f"🖼️ **{user}**'s avatar:\n{user.display_avatar.with_size(1024).url}")


STATUS_MAP = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
    "offline": discord.Status.invisible,
}


@bot.command(name="status")
async def status(ctx, new_status: str):
    st = STATUS_MAP.get(new_status.lower())
    if st is None:
        return await temp(ctx, f"❌ Usage: {usage('status')}")
    await bot.change_presence(status=st, activity=_current_custom_activity())
    await temp(ctx, f"✅ Status set to **{st.name}**.")


def _current_custom_activity():
    for act in getattr(bot, "activities", ()) or ():
        if isinstance(act, discord.CustomActivity):
            return act
    return None


def _current_status():
    st = getattr(bot, "status", None)
    return st if isinstance(st, discord.Status) else discord.Status.online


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
    expr = expr.replace("^", "**").replace("x", "*").replace("×", "*").replace("÷", "/")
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
    await out(ctx.channel, f"🧮 `{expression}` = **{result:,}**" if isinstance(result, int) else f"🧮 `{expression}` = **{result:.10g}**")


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
    lines = ["📝 **Your notes**"] + [f"**{i}.** {n['text']} — <t:{n['time']}:R>" for i, n in enumerate(DATA["notes"], 1)]
    await out_long(ctx.channel, "\n".join(lines), delete_after=30)


@bot.command(name="delnote")
async def delnote(ctx, number: int):
    if not 1 <= number <= len(DATA["notes"]):
        return await temp(ctx, f"❌ No note #{number}.")
    DATA["notes"].pop(number - 1)
    save_data()
    await temp(ctx, f"🗑️ Deleted note #{number}.")


# ============================================================================
# FUN COMMANDS
# ============================================================================
@bot.command(name="choose", aliases=["pick"])
async def choose(ctx, *, options: str):
    opts = [o.strip() for o in options.split("|") if o.strip()]
    if len(opts) < 2:
        return await temp(ctx, f"❌ Give at least 2 options: {usage('choose')}")
    await out(ctx.channel, f"🤔 I choose: **{random.choice(opts)}**")


@bot.command(name="coinflip", aliases=["flip", "cf"])
async def coinflip(ctx):
    await out(ctx.channel, f"🪙 **{random.choice(['Heads', 'Tails'])}**!")


@bot.command(name="roll", aliases=["dice"])
async def roll(ctx, dice: str = "1d6"):
    m = re.fullmatch(r"(\d*)d(\d+)", dice.lower())
    if not m:
        return await temp(ctx, f"❌ Usage: {usage('roll')}")
    n, sides = int(m.group(1) or 1), int(m.group(2))
    if not (1 <= n <= 50 and 2 <= sides <= 1000):
        return await temp(ctx, "❌ 1-50 dice, 2-1000 sides.")
    rolls = [random.randint(1, sides) for _ in range(n)]
    detail = f" ({', '.join(map(str, rolls))})" if n > 1 else ""
    await out(ctx.channel, f"🎲 `{n}d{sides}` → **{sum(rolls)}**{detail}")


EIGHT_BALL = ["It is certain.", "Without a doubt.", "Yes, definitely.", "Most likely.", "Outlook good.",
              "Signs point to yes.", "Reply hazy, try again.", "Ask again later.", "Cannot predict now.",
              "Don't count on it.", "My reply is no.", "Outlook not so good.", "Very doubtful."]


@bot.command(name="8ball", aliases=["eightball"])
async def eightball(ctx, *, question: str):
    await out(ctx.channel, f"🎱 **{question}**\n> {random.choice(EIGHT_BALL)}")


@bot.command(name="mock")
async def mock(ctx, *, text: str):
    await out(ctx.channel, "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(text)))


@bot.command(name="reverse")
async def reverse(ctx, *, text: str):
    await out(ctx.channel, text[::-1])


@bot.command(name="shrug")
async def shrug(ctx, *, text: str = ""):
    await out(ctx.channel, f"{text} ¯\\\\_(ツ)\\_/¯".strip())


@bot.command(name="lenny")
async def lenny(ctx):
    await out(ctx.channel, "( ͡° ͜ʖ ͡°)")


# ============================================================================
# RUN
# ============================================================================
if __name__ == "__main__":
    if not TOKEN or TOKEN == "PASTE_YOUR_TOKEN_HERE":
        _fatal("Put your token in TOKEN at the top of selfbot.py")
    # sanity: every command has help text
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
