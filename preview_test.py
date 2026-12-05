"""Try the preview without Discord: python preview_test.py NVDA BTC "$TSLA is up"

Prints each quote and writes the chart to previews/<SYMBOL>.png.
Reads FINNHUB_API_KEY from .env like the bot does.
"""
import logging
import os
import sys

from dotenv import load_dotenv

load_dotenv()
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

from quotes import fetch_quote, find_symbols, fmt_price, render_sparkline  # noqa: E402

text = " ".join(sys.argv[1:]) or "$NVDA $BTC $SPX"
symbols = find_symbols(text, 10) or [s.lstrip("$") for s in sys.argv[1:]]
os.makedirs("previews", exist_ok=True)

for sym in symbols:
    q = fetch_quote(sym)
    if not q:
        print(f"{sym}: not found")
        continue
    png = render_sparkline(q)
    path = os.path.join("previews", f"{q.symbol}.png")
    if png:
        with open(path, "wb") as f:
            f.write(png)
    print(f"{q.name} | {q.symbol} {fmt_price(q.price)} {q.change_pct:+.2f}% {q.change_label} "
          f"| {q.source}{' real-time' if q.realtime else ' delayed'} | {q.exchange} "
          f"| {len(q.closes)} pts | {q.url}" + (f" -> {path}" if png else " (no chart)"))
    if q.ext_price is not None:
        n_ext = int(q.ext_mask.sum()) if q.ext_mask is not None else 0
        print(f"    {q.ext_label}: {fmt_price(q.ext_price)} {q.ext_change_pct:+.2f}% "
              f"({n_ext} extended-hours chart points)")
