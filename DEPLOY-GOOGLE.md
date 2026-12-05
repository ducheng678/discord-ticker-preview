# Run the bot 24/7 on Google Cloud (free e2-micro)

Google Cloud gives every account **one e2-micro VM free each month**, as long as you follow its rules.
Three settings decide whether it stays free, and they're marked **💲** below:

- the **region**: only three US regions are free
- the **disk type**: it must be **Standard**, because the default "Balanced" type is billed
- **no backups or snapshots**: these are billed

## 1. Create the account and project

1. Go to https://console.cloud.google.com and sign in with a Google account.
2. Accept the terms and set up billing (needs a credit card). New accounts get a $300 trial for 90 days.
   The e2-micro free tier is separate from the trial and continues after it ends.
3. When the trial ends, Google asks you to **Activate full account** (a banner at the top of the console).
   Do it, otherwise the VM stops. The e2-micro stays free after activating.
4. At the top, click the project picker → **New project** → name it `ticker-bot` → **Create**. Then make sure it's selected.
5. Go to **☰ → Compute Engine → VM instances**. If it asks, click **Enable** for the Compute Engine API (takes about a minute).

## 2. Create the VM

On **VM instances**, click **Create instance**:

| Section | Setting |
|---|---|
| Name | `ticker-bot` |
| 💲 **Region** | **us-west1 (Oregon)**, **us-central1 (Iowa)** or **us-east1 (South Carolina)**. Any zone is fine. |
| Machine configuration | Series **E2** → Machine type **e2-micro** (2 vCPU shared, 1 GB memory) |
| OS and storage → **Change** | Operating system **Ubuntu**, version **Ubuntu 24.04 LTS** (the **x86/64** one, *not* "Arm64" and *not* "Minimal"). 💲 **Boot disk type: Standard persistent disk**. Size: 10–30 GB. Click **Select**. |
| 💲 Data protection | **No backups** (untick any snapshot schedule) |
| Networking → Firewall | Leave both HTTP/HTTPS boxes **unticked**. The bot doesn't need them. |
| Security → Manage access → **Add manually generated SSH keys** → **Add item** | Paste your public key (one line, starting with `ssh-ed25519` and ending with `botadmin`). |

The price estimate on the right may show a monthly cost. That's the list price before the free tier.
It usually also shows a line like "744 hours of e2-micro free per month".

Click **Create**. When the green check appears, copy the **External IP** from the VM list.

## 3. Upload and start the bot (one command)

Open PowerShell on your PC and run:

```powershell
cd "path\to\this\project"
```

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\deploy.ps1 -Server EXTERNAL_IP -Key "$env:USERPROFILE\.ssh\ticker-bot" -User botadmin
```

- The first run takes 3–5 minutes. It ends with `Logged in as <your bot's name>` and `Done`.
- The bot then runs as a system service. It restarts automatically after a crash or a VM reboot.

> **Stop the copy on your PC once the server's copy is running.** Otherwise every `$NVDA` gets two replies.

## 4. Updating the bot later

After changing the code or `.env`, run the same `deploy.ps1` command again.

## 5. Checking on it

Connect to the server:

```powershell
ssh -i "$env:USERPROFILE\.ssh\ticker-bot" botadmin@EXTERNAL_IP
```

Then, on the server:

| What | Command |
|---|---|
| Is it running? | `systemctl status ticker-bot` |
| Live log (Ctrl+C to exit) | `journalctl -u ticker-bot -f` |
| Restart | `sudo systemctl restart ticker-bot` |

## Keeping it free

- Set a budget alert: **☰ → Billing → Budgets & alerts → Create budget**, with an amount of $1 and alerts at 50% and 100%. You'll get an email if anything starts costing money.
- One e2-micro only. A second VM, or any other machine type, is billed.
- The free tier includes 1 GB of outgoing traffic a month from North America. This bot sends a small chart image (about 15 KB) per preview, so a normal group chat stays far below that.
