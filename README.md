# $SYMBOL preview bot for Discord

When someone types `$NVDA`, `$BTC` or `$SPX` in chat, the bot replies with a card showing the
name, price, daily change and an intraday sparkline (green when up, red when down), like X does.
There is also a `/quote NVDA` slash command.

- Clicking the card title opens the symbol's TradingView chart.
- Up to 3 symbols per message. The same symbol is shown at most once a minute per channel.
  Both limits can be changed in `.env`.
- The bot ignores `$100`, unknown words like `$LOL`, and anything inside `code blocks`.
- `$BTC`, `$ETH`, `$SOL` … mean crypto. `$SPX`, `$NDX`, `$VIX` mean indices.
  Edit `CRYPTO` and `INDICES` in `quotes.py` to add more.

## Where prices come from

| What | Price | Chart line | Key needed |
|---|---|---|---|
| US stocks and ETFs | **Finnhub**, real-time | Yahoo, up to ~15 min behind; the live price is added as the last point | Free Finnhub key |
| Crypto | **Binance**, real-time; change is over 24h | Binance, last 24h | None |
| Indices (`$SPX` …) and non-US stocks | Yahoo Finance, may be delayed | Yahoo | None |

- If Finnhub or Binance is down or doesn't know a symbol, the bot falls back to Yahoo.
- Without `FINNHUB_API_KEY`, stocks use Yahoo too.
- Crypto that isn't in the list (for example `$WIF`) is still found if Binance lists it against USDT.
- Each card's footer names its data source and says whether the price is real-time.
- Finnhub's free plan allows 60 requests a minute. The bot remembers prices for 15 seconds,
  company names for as long as it runs, and unknown `$WORDS` for 10 minutes, so normal chat
  stays well under that limit.

## 1. Create the bot (one time)

1. Go to https://discord.com/developers/applications, click **New Application**, and give it a name.
2. Open **Bot**, click **Reset Token**, and copy the token. Keep it secret.
3. On the same **Bot** page, under *Privileged Gateway Intents*, turn on **Message Content Intent**.
   Without it, the bot cannot read `$NVDA` in messages.
4. Open **OAuth2 → URL Generator**:
   - Scopes: `bot`, `applications.commands`
   - Bot permissions: View Channels, Send Messages, Embed Links, Attach Files, Read Message History
   - Open the generated URL and pick your server. You need **Manage Server** permission on that server.

## 2. Get a Finnhub key (free, for real-time stock prices)

Sign up at https://finnhub.io/register. The API key is shown on your dashboard.

## 3. Run it

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # then put DISCORD_TOKEN and FINNHUB_API_KEY in .env
.\.venv\Scripts\python bot.py
```

To test the quotes and charts without Discord, run `.\.venv\Scripts\python preview_test.py NVDA BTC`.
The charts are written to `previews/`.

## 4. Keep it online

The bot only works while `bot.py` is running. For 24/7 uptime, run it on a server.
- **Daytime only, free:** GitHub Actions. See [DEPLOY-GITHUB.md](DEPLOY-GITHUB.md).
- **24/7 on a cloud VM:** see [DEPLOY-GOOGLE.md](DEPLOY-GOOGLE.md) or [DEPLOY-ORACLE.md](DEPLOY-ORACLE.md).
