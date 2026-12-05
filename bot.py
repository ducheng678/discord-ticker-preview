"""Discord bot: type $NVDA in chat and get a price preview card back.

Also adds a /quote slash command for looking a symbol up on purpose.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import re
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from dotenv import load_dotenv

from quotes import DOWN_COLOR, UP_COLOR, Quote, fetch_quote, find_symbols, fmt_price, render_sparkline

load_dotenv()
TOKEN = os.environ.get("DISCORD_TOKEN")
MAX_PREVIEWS = int(os.environ.get("MAX_PREVIEWS_PER_MESSAGE", "3"))
COOLDOWN = int(os.environ.get("CHANNEL_COOLDOWN_SECONDS", "60"))

log = logging.getLogger("cashtag-bot")

intents = discord.Intents.default()
intents.message_content = True  # must also be switched on in the Developer Portal
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

_last_preview: dict[tuple[int, str], float] = {}  # (channel id, symbol) -> time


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
        timestamp=datetime.now(timezone.utc),
    )
    if q.logo.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):  # Discord can't show SVG
        embed.set_thumbnail(url=q.logo)

    ref = "24h ago" if q.change_label == "24h" else "prev close"
    parts = [q.exchange] if q.exchange else []
    parts.append(f"{ref} {fmt_price(q.ref_price)}")
    parts.append(f"{q.source}, {'real-time' if q.realtime else 'may be delayed'}")
    if q.ext_price is not None and q.source != "Yahoo Finance":
        parts.append(f"{q.ext_label.lower()}: Yahoo")
    if q.chart_note:
        parts.append(q.chart_note)
    embed.set_footer(text=" · ".join(parts))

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


@client.event
async def on_message(message: discord.Message):
    if message.author.bot or "$" not in message.content:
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
    client.run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
