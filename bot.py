"""Discord bot: type $NVDA in chat and get a price preview card back.

Also adds a /quote slash command for looking a symbol up on purpose, and an optional
fixed auto-reply to chosen people (AUTO_REPLY_USER and AUTO_REPLY_TEXT).
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import time

import discord
from discord import app_commands
from dotenv import load_dotenv

from quotes import DOWN_COLOR, UP_COLOR, Quote, fetch_quote, find_symbols, fmt_price, render_sparkline

load_dotenv()
TOKEN = os.environ.get("DISCORD_TOKEN")
MAX_PREVIEWS = int(os.environ.get("MAX_PREVIEWS_PER_MESSAGE", "3"))
COOLDOWN = int(os.environ.get("CHANNEL_COOLDOWN_SECONDS", "60"))
# Auto-reply: off unless both the users and the text are set. Never log either one:
# the GitHub Actions logs of this repo are public.
# Usernames or user IDs, separated by commas (spaces, new lines and Chinese commas work too).
AUTO_REPLY_USERS = {u.lstrip("@").lower()
                    for u in re.split(r"[\s,;，、；]+", os.environ.get("AUTO_REPLY_USER", ""))} - {""}
AUTO_REPLY_TEXT = os.environ.get("AUTO_REPLY_TEXT", "").strip()[:2000]  # Discord's message limit
AUTO_REPLY_COOLDOWN = float(os.environ.get("AUTO_REPLY_COOLDOWN_MINUTES") or "10") * 60

log = logging.getLogger("cashtag-bot")

intents = discord.Intents.default()
intents.message_content = True  # must also be switched on in the Developer Portal
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

_last_preview: dict[tuple[int, str], float] = {}  # (channel id, symbol) -> time
_last_auto_reply: dict[tuple[int, int], float] = {}  # (channel id, user id) -> time


def build_preview(q: Quote) -> tuple[discord.Embed, discord.File | None]:
    """Embed + chart attachment for one quote (no attachment if there's no chart data)."""
    arrow = "▲" if q.up else "▼"
    cur = "$" if q.currency == "USD" else f"{q.currency} "
    change = fmt_price(abs(q.change))
    desc = (
        f"**{q.symbol}**  **{cur}{fmt_price(q.price)}**  "
        f"{arrow} {'+' if q.up else '-'}{change} ({q.change_pct:+.2f}%) {q.change_label}"
    )
    if q.ext_price is not None:
        ext_up = q.ext_change >= 0
        desc += (
            f"\n{q.ext_label}: **{cur}{fmt_price(q.ext_price)}**  "
            f"{'▲' if ext_up else '▼'} {'+' if ext_up else '-'}{fmt_price(abs(q.ext_change))} "
            f"({q.ext_change_pct:+.2f}%)"
        )
    embed = discord.Embed(
        title=q.name,
        url=q.url,  # TradingView chart
        description=desc,
        color=discord.Color.from_str(UP_COLOR if q.up else DOWN_COLOR),
    )
    if q.logo.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):  # Discord can't show SVG
        embed.set_thumbnail(url=q.logo)

    png = render_sparkline(q)
    if not png:
        return embed, None
    fname = re.sub(r"[^A-Za-z0-9_-]", "_", q.symbol) + ".png"
    embed.set_image(url=f"attachment://{fname}")
    return embed, discord.File(fp=io.BytesIO(png), filename=fname)


async def previews_for(symbols: list[str]) -> list[tuple[discord.Embed, discord.File | None]]:
    async def one(sym: str):
        try:
            q = await asyncio.to_thread(fetch_quote, sym)
            return await asyncio.to_thread(build_preview, q) if q else None
        except Exception:
            log.exception("lookup failed for %s", sym)
            return None

    results = await asyncio.gather(*(one(s) for s in symbols))
    return [r for r in results if r]


@client.event
async def on_ready():
    await tree.sync()
    log.info("Logged in as %s (%s)", client.user, client.user.id)


async def auto_reply(message: discord.Message) -> None:
    """Answer the configured people with the fixed text, at most once per cooldown per person and channel."""
    if not (AUTO_REPLY_USERS and AUTO_REPLY_TEXT and message.guild):
        return
    # the unique username, not the display name: anyone can copy a display name
    if AUTO_REPLY_USERS.isdisjoint((str(message.author.id), message.author.name.lower())):
        return
    now = time.time()
    key = (message.channel.id, message.author.id)
    if now - _last_auto_reply.get(key, 0) < AUTO_REPLY_COOLDOWN:
        return
    _last_auto_reply[key] = now
    try:
        # no pings, even if the text contains @everyone or a mention
        await message.reply(AUTO_REPLY_TEXT, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:  # must not stop the price cards
        log.warning("auto-reply failed: HTTP %s", e.status)


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    await auto_reply(message)
    if "$" not in message.content:
        return

    now = time.time()
    symbols = []
    for sym in find_symbols(message.content, MAX_PREVIEWS):
        key = (message.channel.id, sym)
        if now - _last_preview.get(key, 0) >= COOLDOWN:
            symbols.append(sym)
    if not symbols:
        return

    async with message.channel.typing():
        items = await previews_for(symbols)
    if not items:
        return  # unknown symbols ($LOL etc.) are ignored silently
    for sym in symbols:
        _last_preview[(message.channel.id, sym)] = now

    await message.reply(
        embeds=[e for e, _ in items],
        files=[f for _, f in items if f],
        mention_author=False,
    )


@tree.command(name="quote", description="Show a price preview for a ticker, e.g. NVDA or BTC")
@app_commands.describe(symbol="Ticker symbol, with or without the $")
async def quote_cmd(interaction: discord.Interaction, symbol: str):
    await interaction.response.defer()
    items = await previews_for([symbol.strip().lstrip("$")])
    if not items:
        await interaction.followup.send(f"Couldn't find `{symbol}`.", ephemeral=True)
        return
    embed, file = items[0]
    await interaction.followup.send(embed=embed, **({"file": file} if file else {}))


def main():
    if not TOKEN:
        raise SystemExit("DISCORD_TOKEN is not set. Copy .env.example to .env and add your bot token.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # unknown $WORDS are normal, not errors
    if not os.environ.get("FINNHUB_API_KEY"):
        log.warning("FINNHUB_API_KEY is not set: stock prices will come from Yahoo and may be delayed")
    if AUTO_REPLY_USERS and AUTO_REPLY_TEXT:
        log.info("Auto-reply is on")
    elif AUTO_REPLY_USERS or AUTO_REPLY_TEXT:
        log.warning("Auto-reply is off: set both AUTO_REPLY_USER and AUTO_REPLY_TEXT")
    client.run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
