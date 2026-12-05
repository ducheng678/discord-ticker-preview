# Run the bot 24/7 on Oracle Cloud (free)

The bot only makes outgoing connections, to Discord, Finnhub, Binance and Yahoo.
So you don't need to open any ports or set up a firewall. You need:
**a free Oracle account → one small VM → one command from your PC.**

## 1. Create an Oracle Cloud account

1. Sign up at https://signup.cloud.oracle.com.
   - Oracle asks for a credit card to verify you're a real person. Always Free resources are not charged.
   - **Home region:** pick one close to you. **You can't change it later**, and free VMs only run in your home region.
2. Wait for the "account is ready" email. It can take anywhere from a few minutes to an hour.

## 2. Create the VM

In the Oracle Cloud console: **☰ menu → Compute → Instances → Create instance**.

| Setting | Choose |
|---|---|
| Name | `ticker-bot` |
| Image | **Canonical Ubuntu 24.04**: click *Change image* → Ubuntu |
| Shape | Click *Change shape*, then pick **Ampere → VM.Standard.A1.Flex** with 1 OCPU and 6 GB memory. If Oracle says "out of capacity", pick **Specialty and previous generation → VM.Standard.E2.1.Micro** instead. Both are labelled *Always Free-eligible*. |
| Networking | Leave the defaults. Make sure **Assign a public IPv4 address** is on. |
| Add SSH keys | **Generate a key pair for me** → click **Save private key**. Keep this file safe; it's the only way into the server. |

Click **Create**. When the status turns green (**Running**), copy the **Public IP address** from the instance page.

## 3. Upload and start the bot (one command)

Open PowerShell on your PC and run these two commands. Replace the IP address and the key path with yours:

```powershell
cd "path\to\this\project"
```

```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\deploy.ps1 -Server 123.45.67.89 -Key "C:\path\to\ssh-key.key"
```

- `-ExecutionPolicy Bypass` lets this one script run without changing your Windows settings.
- The first run takes 3–5 minutes while the server installs Python packages.
- It ends with `Logged in as <your bot's name>` and `Done`.

From then on, the bot runs as a system service on the server. It restarts automatically if it crashes or if the VM reboots.

> **Stop the copy on your PC once the server's copy is running.** Otherwise every `$NVDA` gets two replies.

## 4. Updating the bot later

After changing the code or `.env`, run the same `deploy.ps1` command again. It uploads the new files and restarts the bot.

## 5. Checking on it

Connect to the server:

```powershell
ssh -i "C:\path\to\your.key" ubuntu@123.45.67.89
```

Then, on the server:

| What | Command |
|---|---|
| Is it running? | `systemctl status ticker-bot` |
| Live log (Ctrl+C to exit) | `journalctl -u ticker-bot -f` |
| Restart | `sudo systemctl restart ticker-bot` |
| Stop | `sudo systemctl stop ticker-bot` |

## ⚠️ Oracle reclaims idle free VMs

Oracle's rules say an **Always Free** VM can be reclaimed if it stays mostly idle for 7 days.
"Mostly idle" means low CPU, network and memory use. A chat bot is idle most of the time, so this
can happen to yours.

**How to prevent it:** in the console go to **☰ → Billing & Cost Management → Upgrade and Manage Payment**
and upgrade the account to **Pay As You Go**. Always Free resources stay free after the upgrade, and the idle-reclaim rule
doesn't apply to paid accounts. To be safe, also set a **budget alert**
(**Billing → Budgets → Create budget**, for example $1) so you get an email if anything ever starts costing money.

If you'd rather not upgrade and Oracle does reclaim the VM, create a new one (step 2) and run
`deploy.ps1` again. All the bot's settings are in the files on your PC.
