"""Quote lookup and sparkline rendering for $SYMBOL previews.

Where prices come from:
  - US stocks / ETFs: Finnhub (real-time, free key). Chart line from Yahoo intraday.
  - Crypto: Binance public market data (real-time, no key). Chart from Binance too.
  - Indices, non-US symbols, and anything the above can't find: Yahoo Finance (may be delayed).
Card titles link to the symbol's TradingView chart.

Everything here is blocking; the bot calls it through asyncio.to_thread.
"""
from __future__ import annotations

import io
import logging
import os
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote as urlquote

import matplotlib

matplotlib.use("Agg")  # headless rendering
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402
import yfinance as yf  # noqa: E402
from matplotlib.colors import to_rgb  # noqa: E402

log = logging.getLogger("cashtag-bot.quotes")

UP_COLOR = "#16c784"
DOWN_COLOR = "#ea3943"

# Crypto: what people type -> (display name, Yahoo fallback symbol). Binance pair is <BASE>USDT.
CRYPTO = {
    "BTC": ("Bitcoin", "BTC-USD"), "ETH": ("Ethereum", "ETH-USD"), "SOL": ("Solana", "SOL-USD"),
    "XRP": ("XRP", "XRP-USD"), "DOGE": ("Dogecoin", "DOGE-USD"), "ADA": ("Cardano", "ADA-USD"),
    "AVAX": ("Avalanche", "AVAX-USD"), "BNB": ("BNB", "BNB-USD"), "LTC": ("Litecoin", "LTC-USD"),
    "LINK": ("Chainlink", "LINK-USD"), "DOT": ("Polkadot", "DOT-USD"), "SHIB": ("Shiba Inu", "SHIB-USD"),
    "PEPE": ("Pepe", "PEPE24478-USD"), "TON": ("Toncoin", "TON11419-USD"), "TRX": ("TRON", "TRX-USD"),
    "SUI": ("Sui", "SUI20947-USD"), "ARB": ("Arbitrum", "ARB11841-USD"),
}

# Indices: what people type -> (Yahoo symbol, TradingView symbol)
INDICES = {
    "SPX": ("^GSPC", "SP:SPX"), "NDX": ("^NDX", "NASDAQ:NDX"), "DJI": ("^DJI", "DJ:DJI"),
    "VIX": ("^VIX", "TVC:VIX"), "RUT": ("^RUT", "TVC:RUT"),
}

# $NVDA, $brk.b, $BRK-B ... but not $100, US$5, or $$
TICKER_RE = re.compile(r"(?<![A-Za-z0-9_$])\$([A-Za-z]{1,6}(?:[.\-][A-Za-z]{1,3})?)(?![A-Za-z0-9_$])")
_CODE_RE = re.compile(r"```.*?```|`[^`]*`", re.S)


def find_symbols(text: str, limit: int = 3) -> list[str]:
    """Return unique cashtags in the order they appear (code blocks ignored)."""
    text = _CODE_RE.sub(" ", text)
    seen: list[str] = []
    for m in TICKER_RE.finditer(text):
        sym = m.group(1).upper().replace("-", ".")  # BRK-B and BRK.B are the same
        if sym not in seen:
            seen.append(sym)
        if len(seen) >= limit:
            break
    return seen


@dataclass
class Quote:
    symbol: str            # what the user typed, e.g. NVDA
    name: str
    price: float
    ref_price: float       # previous close (stocks) or price 24h ago (crypto)
    currency: str
    exchange: str
    closes: np.ndarray     # series for the sparkline (may be empty)
    source: str            # "Finnhub", "Binance", "Yahoo Finance"
    realtime: bool
    tv_symbol: str         # e.g. NASDAQ:NVDA, BINANCE:BTCUSDT
    change_label: str = "today"
    logo: str = ""
    chart_note: str = field(default="")  # e.g. "chart: Yahoo" when it differs from source
    # Pre-market / after-hours trading (US stocks). ext_price is compared with `price`,
    # which is then the last regular-session close.
    ext_label: str = ""                  # "Pre-market" or "After hours"
    ext_price: float | None = None
    ext_mask: np.ndarray | None = None   # True for chart points outside 9:30-16:00 ET

    @property
    def change(self) -> float:
        return self.price - self.ref_price

    @property
    def change_pct(self) -> float:
        return (self.change / self.ref_price * 100) if self.ref_price else 0.0

    @property
    def up(self) -> bool:
        return self.change >= 0

    @property
    def live_price(self) -> float:
        """Most recent trade: extended-hours price if there is one."""
        return self.ext_price if self.ext_price is not None else self.price

    @property
    def ext_change(self) -> float:
        return (self.ext_price - self.price) if self.ext_price is not None else 0.0

    @property
    def ext_change_pct(self) -> float:
        return (self.ext_change / self.price * 100) if self.price else 0.0

    @property
    def url(self) -> str:
        return f"https://www.tradingview.com/chart/?symbol={urlquote(self.tv_symbol, safe=':')}"


_http = requests.Session()
_http.headers["User-Agent"] = "discord-cashtag-preview/1.0"
TIMEOUT = 6


def _get_json(url: str, params: dict) -> object:
    r = _http.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------- Binance (crypto)

# data-api.binance.vision is Binance's public market-data mirror; it also works where
# api.binance.com is geo-blocked (e.g. HTTP 451 from US servers).
BINANCE_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]


def _binance(path: str, params: dict) -> object:
    err: Exception | None = None
    for host in BINANCE_HOSTS:
        try:
            return _get_json(host + path, params)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 400:
                raise  # unknown pair: other hosts will say the same
            err = e
        except requests.RequestException as e:
            err = e
    raise err  # type: ignore[misc]


def fetch_binance(base: str) -> Quote | None:
    pair = f"{base}USDT"
    try:
        t = _binance("/api/v3/ticker/24hr", {"symbol": pair})
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 400:
            return None  # Binance doesn't list it
        raise
    klines = _binance("/api/v3/klines", {"symbol": pair, "interval": "15m", "limit": 96})
    closes = np.array([float(k[4]) for k in klines])
    name = CRYPTO.get(base, (base, ""))[0]
    return Quote(
        symbol=base, name=name, price=float(t["lastPrice"]), ref_price=float(t["openPrice"]),
        currency="USD", exchange="Binance", closes=closes, source="Binance", realtime=True,
        tv_symbol=f"BINANCE:{pair}", change_label="24h",
    )


# ---------------------------------------------------------------- Finnhub (US stocks)

_profile_cache: dict[str, dict] = {}


def _finnhub(path: str, params: dict, key: str) -> dict:
    data = _get_json(f"https://finnhub.io/api/v1{path}", {**params, "token": key})
    return data if isinstance(data, dict) else {}


def _tv_exchange(finnhub_exchange: str) -> str:
    ex = finnhub_exchange.upper()
    if "NASDAQ" in ex:
        return "NASDAQ"
    if "NYSE ARCA" in ex:
        return "AMEX"  # TradingView lists NYSE Arca ETFs under AMEX
    if "NEW YORK" in ex or "NYSE" in ex:
        return "NYSE"
    return ""


def fetch_finnhub(sym: str, key: str) -> Quote | None:
    q = _finnhub("/quote", {"symbol": sym}, key)
    if not q.get("c"):  # Finnhub answers unknown symbols with all zeros
        return None

    if sym not in _profile_cache:  # name/exchange/logo rarely change: fetch once
        _profile_cache[sym] = _finnhub("/stock/profile2", {"symbol": sym}, key)
    prof = _profile_cache[sym]

    # Finnhub's free plan has no intraday candles, so the line comes from Yahoo.
    # Its quote also stops at the 16:00 ET close, so pre-market/after-hours prices come from Yahoo.
    ysym = sym.replace(".", "-")
    closes, ext_mask = _yahoo_intraday(ysym, prepost=True)
    ext = _yahoo_extended(ysym)
    # profile2 is empty for ETFs (SPY, QQQ ...): take the name from Yahoo then
    name = prof.get("name") or _yahoo_info(ysym)["name"] or sym
    exchange = prof.get("exchange", "")
    tv_ex = _tv_exchange(exchange)
    return Quote(
        symbol=sym, name=name, price=float(q["c"]), ref_price=float(q.get("pc") or q["c"]),
        currency=prof.get("currency") or "USD", exchange=_short_exchange(exchange) if exchange else "",
        closes=closes, source="Finnhub", realtime=True,
        tv_symbol=f"{tv_ex}:{sym}" if tv_ex else sym, logo=prof.get("logo", ""),
        chart_note="chart: Yahoo" if len(closes) else "",
        change_label="at close" if ext else "today",
        ext_label=ext[0] if ext else "", ext_price=ext[1] if ext else None, ext_mask=ext_mask,
    )


def _short_exchange(ex: str) -> str:
    ex_u = ex.upper()
    if "NASDAQ" in ex_u:
        return "NASDAQ"
    if "NYSE ARCA" in ex_u:
        return "NYSE Arca"
    if "NEW YORK" in ex_u or "NYSE" in ex_u:
        return "NYSE"
    return ex.title()


# ---------------------------------------------------------------- Yahoo (fallback)

_yahoo_info_cache: dict[str, dict] = {}


def _yahoo_info(ysym: str) -> dict:
    """Name and exchange from Yahoo, cached for the life of the bot."""
    if ysym not in _yahoo_info_cache:
        try:
            info = yf.Ticker(ysym).get_info()
            _yahoo_info_cache[ysym] = {
                "name": info.get("shortName") or info.get("longName"),
                "exchange": info.get("fullExchangeName") or info.get("exchange") or "",
            }
        except Exception:
            _yahoo_info_cache[ysym] = {"name": None, "exchange": ""}
    return _yahoo_info_cache[ysym]


REGULAR_OPEN, REGULAR_CLOSE = 9 * 60 + 30, 16 * 60  # US stocks, minutes after midnight ET


def _yahoo_intraday(ysym: str, prepost: bool = False) -> tuple[np.ndarray, np.ndarray | None]:
    """Intraday closes for the chart, and (with prepost) a mask of extended-hours points.

    Returns (empty array, None) on failure.
    """
    try:
        t = yf.Ticker(ysym)
        hist = t.history(period="1d", interval="5m", prepost=prepost)
        if len(hist) < 2:  # new session just opened, or thinly traded
            hist = t.history(period="5d", interval="30m", prepost=prepost)
        hist = hist.dropna(subset=["Close"])
        if hist.empty:
            return np.array([]), None
        closes = hist["Close"].to_numpy()
        if not prepost:
            return closes, None
        idx = hist.index.tz_convert("America/New_York")
        minutes = idx.hour * 60 + idx.minute
        ext = ~((minutes >= REGULAR_OPEN) & (minutes < REGULAR_CLOSE))
        return closes, np.asarray(ext, dtype=bool)
    except Exception:
        log.debug("yahoo intraday failed for %s", ysym, exc_info=True)
        return np.array([]), None


def _yahoo_extended(ysym: str) -> tuple[str, float] | None:
    """("Pre-market" | "After hours", price) when the latest trade is outside regular hours.

    Uses Yahoo's quote, which keeps updating after 16:00 ET (and from 04:00 ET pre-market).
    Returns None during regular hours, or when there was no extended-hours trading since the close.
    """
    try:
        info = yf.Ticker(ysym).get_info()
    except Exception:
        log.debug("yahoo extended-hours lookup failed for %s", ysym, exc_info=True)
        return None
    _yahoo_info_cache.setdefault(ysym, {
        "name": info.get("shortName") or info.get("longName"),
        "exchange": info.get("fullExchangeName") or info.get("exchange") or "",
    })
    state = (info.get("marketState") or "").upper()
    if state == "REGULAR":
        return None
    reg_t = info.get("regularMarketTime") or 0
    pre, pre_t = info.get("preMarketPrice"), info.get("preMarketTime") or 0
    post, post_t = info.get("postMarketPrice"), info.get("postMarketTime") or 0
    if state == "PRE" and pre and pre_t > reg_t:
        return "Pre-market", float(pre)
    if post and post_t > reg_t:  # after hours, overnight, weekend: last after-hours trade
        return "After hours", float(post)
    if pre and pre_t > reg_t:
        return "Pre-market", float(pre)
    return None


def fetch_yahoo(sym: str, ysym: str, tv_symbol: str, name: str | None = None,
                extended: bool = False) -> Quote | None:
    """extended=True for US stocks: adds pre-market/after-hours price and chart points."""
    closes, ext_mask = _yahoo_intraday(ysym, prepost=extended)
    if len(closes) == 0:
        return None
    t = yf.Ticker(ysym)
    try:
        fi = t.fast_info
        price = float(fi.last_price or closes[-1])
        ref = float(fi.previous_close or closes[0])
        currency = fi.currency or "USD"
    except Exception:
        price, ref, currency = float(closes[-1]), float(closes[0]), "USD"

    ext = _yahoo_extended(ysym) if extended else None
    info = _yahoo_info(ysym)
    return Quote(
        symbol=sym, name=name or info["name"] or sym, price=price, ref_price=ref,
        currency=currency, exchange=info["exchange"], closes=closes,
        source="Yahoo Finance", realtime=False, tv_symbol=tv_symbol,
        change_label="at close" if ext else "today",
        ext_label=ext[0] if ext else "", ext_price=ext[1] if ext else None, ext_mask=ext_mask,
    )


# ---------------------------------------------------------------- dispatcher

_quote_cache: dict[str, tuple[float, Quote | None]] = {}
QUOTE_TTL = 15        # seconds a found quote is reused
NOT_FOUND_TTL = 600   # seconds an unknown $WORD is remembered, to save API quota


def _lookup(sym: str) -> Quote | None:
    if sym in INDICES:
        ysym, tv = INDICES[sym]
        return fetch_yahoo(sym, ysym, tv)

    if sym in CRYPTO:
        try:
            q = fetch_binance(sym)
            if q:
                return q
        except Exception:
            log.warning("Binance failed for %s, falling back to Yahoo", sym, exc_info=True)
        name, ysym = CRYPTO[sym]
        return fetch_yahoo(sym, ysym, f"CRYPTO:{sym}USD", name=name)

    key = os.environ.get("FINNHUB_API_KEY")
    if key:
        try:
            q = fetch_finnhub(sym, key)
            if q:
                return q
        except Exception:
            log.warning("Finnhub failed for %s, falling back to Yahoo", sym, exc_info=True)

    q = fetch_yahoo(sym, sym.replace(".", "-"), sym, extended=True)
    if q:
        return q

    # Last try: a crypto that isn't in the CRYPTO list but trades on Binance ($ARB, $WIF ...)
    if "." not in sym:
        try:
            return fetch_binance(sym)
        except Exception:
            log.debug("Binance fallback failed for %s", sym, exc_info=True)
    return None


def fetch_quote(sym: str) -> Quote | None:
    """Look up a symbol. Returns None when no source knows it."""
    sym = sym.upper().lstrip("$").replace("-", ".")
    cached = _quote_cache.get(sym)
    if cached:
        ts, q = cached
        if time.time() - ts < (QUOTE_TTL if q else NOT_FOUND_TTL):
            return q
    q = _lookup(sym)
    _quote_cache[sym] = (time.time(), q)
    return q


# ---------------------------------------------------------------- rendering

def render_sparkline(q: Quote, width_px: int = 600, height_px: int = 140) -> bytes | None:
    """Render a red/green line with a fading fill, like the X preview card.

    Returns None when there isn't enough data for a line.
    """
    if len(q.closes) == 0:
        return None
    dpi = 100
    color = UP_COLOR if q.up else DOWN_COLOR
    live = q.live_price
    ext = q.ext_mask if q.ext_mask is not None and len(q.ext_mask) == len(q.closes) \
        else np.zeros(len(q.closes), dtype=bool)
    if q.closes[-1] != live:  # end the line at the live price
        y = np.append(q.closes, live)
        ext = np.append(ext, q.ext_price is not None)
    else:
        y = q.closes
    if len(y) < 2:
        return None
    x = np.arange(len(y))

    fig, ax = plt.subplots(figsize=(width_px / dpi, height_px / dpi), dpi=dpi)
    fig.patch.set_alpha(0)  # transparent: looks right in light and dark Discord
    ax.set_facecolor("none")

    lo, hi = y.min(), y.max()
    pad = (hi - lo) * 0.08 or abs(hi) * 0.01 or 1
    bottom, top = lo - pad, hi + pad

    if ext.any():
        # pre-market / after-hours: lighter line; regular session drawn solid on top
        ax.plot(x, y, color=color, lw=2, alpha=0.4, solid_joinstyle="round")
        ax.plot(x, np.where(ext, np.nan, y), color=color, lw=2, solid_joinstyle="round")
    else:
        ax.plot(x, y, color=color, lw=2, solid_joinstyle="round")
    if bottom <= q.ref_price <= top:  # only when it doesn't squash the line
        ax.axhline(q.ref_price, color="#8a8f98", lw=1, ls=(0, (2, 3)), alpha=0.8)

    # gradient fill under the line, clipped to the area below it
    grad = np.zeros((256, 1, 4))
    grad[..., :3] = to_rgb(color)
    grad[..., 3] = np.linspace(0.35, 0.0, 256)[:, None]
    fill = ax.fill_between(x, y, bottom, color="none")
    im = ax.imshow(grad, aspect="auto", extent=[x[0], x[-1], bottom, top],
                   origin="upper", zorder=0)
    im.set_clip_path(fill.get_paths()[0], transform=ax.transData)

    ax.scatter([x[-1]], [y[-1]], color=color, s=18, zorder=3)
    ax.set_xlim(x[0], x[-1] + max(1, len(x) * 0.01))
    ax.set_ylim(bottom, top)
    ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    plt.close(fig)
    return buf.getvalue()


def fmt_price(p: float) -> str:
    if abs(p) >= 1:
        return f"{p:,.2f}"
    if abs(p) >= 0.01:
        return f"{p:.4f}"
    return f"{p:.8f}".rstrip("0")
