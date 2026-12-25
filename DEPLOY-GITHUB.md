# Run the bot on GitHub Actions (daytime only, free)

The workflow in [.github/workflows/bot.yml](.github/workflows/bot.yml) runs the bot every day
inside a time window, by default **08:00–22:00 US Central time**.

- GitHub stops any job after 6 hours, so the bot runs in sessions of about 5h45m.
  Each session stops the bot cleanly and queues the next one.
  **The bot is offline for about a minute at each handover.**
- Only **one** bot runs at a time. A new session waits until the current one has finished.
- At the end of the window the bot stops, and the next run **waits overnight** until the window
  opens again (in steps of up to about 5h40m), then starts the bot. The chain keeps itself going,
  so the morning start doesn't depend on GitHub's schedule.
- An hourly scheduled run is only a fallback that restarts the chain if it ever breaks.
  GitHub often skips scheduled runs, so after a break the bot can take hours to come back.
  Starting it by hand (below) is quicker.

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

### Auto-reply to chosen people (optional)

The bot can answer certain people's messages with a fixed text. It's off until you add both of these,
each as a **Variable** or a **Secret**:

| Name | Value |
|---|---|
| `AUTO_REPLY_USER` | their Discord username (not the display name) or numeric user ID. For several people, separate them with commas: `name1, name2` |
| `AUTO_REPLY_TEXT` | the text to send |

- **Username or ID:** the username is the smaller name on the person's profile. If they change it, the auto-reply
  stops working. The ID never changes: turn on **User Settings → Advanced → Developer Mode**, then right-click
  the person and choose **Copy User ID**.
- **How often:** at most once every 10 minutes per person and channel. To change it, add the variable
  `AUTO_REPLY_COOLDOWN_MINUTES`, for example `30`. The count starts over when a new session starts.
- **Changes apply when the bot next starts.** To apply them right away, cancel the running job and click **Run workflow**.
- **Variable or secret?** You can see and edit a variable's current value, but it also appears in the run logs,
  which anyone can read in a public repository. A secret stays hidden, even from you.
  If you add both with the same name, the variable is used.
- **To turn it off,** delete either name, from Variables and from Secrets.

## 3. Start it

- **Actions** tab → **Discord bot** → **Run workflow**. Outside the window, the run waits for the window to open.
- To see it working: open the running job and look for `Logged in as ...` in the **Run the bot** step.

## Good to know

- **Stop the bot:** **Actions** → **Stop bot** → **Run workflow**. It disables the **Discord bot** workflow and
  cancels its runs ([.github/workflows/stop.yml](.github/workflows/stop.yml)).
  To turn it back on: **Actions** → **Discord bot** → **Enable workflow**, then **Run workflow**.
- **Updating the code:** push your changes. The next session uses the new code. To switch right away,
  cancel the running job and click **Run workflow**.
- **Cancelled runs in the list are normal.** While a run is going, each new scheduled run waits in line and
  replaces the previous one. GitHub shows the replaced ones as "cancelled".
- **Long runs at night are normal.** They're waiting for the window and use no paid minutes in a public repository.
- **GitHub turns off schedules in public repositories with no activity for 60 days.**
  The **Keepalive** workflow ([.github/workflows/keepalive.yml](.github/workflows/keepalive.yml)) prevents this.
  On the 1st of each month it commits a timestamp to `.github/keepalive`, but only if nobody has committed for 25 days.
  Because of these automatic commits, run `git pull` before you push your own changes.
  If the bot's workflow still gets turned off, re-enable it on the Actions tab.
- **GitHub's schedule is unreliable.** It often starts scheduled runs late or skips most of them.
  Neither the handover between sessions nor the overnight wait relies on it.
- **Don't run a second copy elsewhere,** for example `python bot.py` on your PC, while the workflow
  is running. Otherwise every `$NVDA` gets two replies.
