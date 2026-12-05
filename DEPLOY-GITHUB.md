# Run the bot on GitHub Actions (daytime only, free)

The workflow in [.github/workflows/bot.yml](.github/workflows/bot.yml) runs the bot every day
inside a time window, by default **08:00–22:00 US Central time**.

- GitHub stops any job after 6 hours, so the bot runs in sessions of about 5h45m.
  Each session stops the bot cleanly and queues the next one.
  **The bot is offline for about a minute at each handover.**
- Only **one** bot runs at a time. A new session waits until the current one has finished.
- Outside the window, the hourly check exits within seconds and the bot stays off.

## Requirements

- **The repository must be public.** Private repositories get about 2,000 free minutes a month,
  and a 14-hour day uses about 25,000. Public repositories have no minute limit on GitHub's standard machines.
  Your keys stay private in **Secrets**. The `.env` file is never uploaded, because it's listed in `.gitignore`.
- Be aware that GitHub Actions is meant for building and testing software. GitHub may object
  to using it to keep a bot online.

## 1. Add the keys as Secrets (once)

On GitHub, open the repository → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
Add two secrets, copying each value from your `.env` file:

| Name | Value |
|---|---|
| `DISCORD_TOKEN` | your bot token |
| `FINNHUB_API_KEY` | your Finnhub key |

Or from PowerShell in the project folder. Each command asks you to paste the value:

```powershell
gh secret set DISCORD_TOKEN
```

```powershell
gh secret set FINNHUB_API_KEY
```

## 2. Optional: change the hours

**Settings → Secrets and variables → Actions → Variables tab → New repository variable**:

| Name | Example | Default |
|---|---|---|
| `BOT_TIMEZONE` | `America/New_York`, `Asia/Shanghai` | `America/Chicago` |
| `BOT_DAY_START` | `07:00` | `08:00` |
| `BOT_DAY_END` | `23:30`; `24:00` means midnight | `22:00` |

## 3. Start it

- The hourly schedule starts the bot by itself during the window. The first start may take up to about an hour.
- To start it right away: **Actions** tab → **Discord bot** → **Run workflow**.
- To see it working: open the running job and look for `Logged in as ...` in the **Run the bot** step.

## Good to know

- **Stop the bot:** **Actions** → **Discord bot** → **⋯** → **Disable workflow**. Use **Enable workflow** to turn it back on.
- **Updating the code:** push your changes. The next session uses the new code. To switch right away,
  cancel the running job and click **Run workflow**.
- **Cancelled runs in the list are normal.** While the bot runs, each hourly check waits in line and
  replaces the previous one. GitHub shows the replaced ones as "cancelled".
- **GitHub turns off schedules in public repositories with no activity for 60 days.**
  The **Keepalive** workflow ([.github/workflows/keepalive.yml](.github/workflows/keepalive.yml)) prevents this.
  On the 1st of each month it commits a timestamp to `.github/keepalive`, but only if nobody has committed for 25 days.
  Because of these automatic commits, run `git pull` before you push your own changes.
  If the bot's workflow still gets turned off, re-enable it on the Actions tab.
- **Scheduled starts can be late.** GitHub sometimes starts scheduled runs late or skips them when it's busy.
  The handover between sessions doesn't rely on the schedule, so it isn't affected.
- **Don't run a second copy elsewhere,** for example `python bot.py` on your PC, while the workflow
  is running. Otherwise every `$NVDA` gets two replies.
