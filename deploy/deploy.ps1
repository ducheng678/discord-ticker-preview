<#
Uploads the bot to your Oracle Cloud server and (re)starts it there.
Use it for the first install and again after every code change.

  .\deploy\deploy.ps1 -Server 123.45.67.89 -Key C:\path\to\ssh-key.key
#>
param(
    [Parameter(Mandatory = $true)] [string]$Server,  # the VM's public IP address
    [Parameter(Mandatory = $true)] [string]$Key,     # the private key you downloaded from Oracle
    [string]$User = "ubuntu"                         # default user on Oracle's Ubuntu images
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

foreach ($f in "bot.py", "quotes.py", "requirements.txt", ".env", "deploy\setup.sh", "deploy\ticker-bot.service") {
    if (-not (Test-Path $f)) { throw "Missing $f in $(Get-Location)" }
}
if (-not (Test-Path $Key)) { throw "SSH key not found: $Key" }

# Windows OpenSSH refuses keys that other users can read. Lock the key down to you.
icacls $Key /inheritance:r /grant:r "$($env:USERNAME):(R)" | Out-Null

$archive = "ticker-bot.tgz"  # relative path: scp can mistake "C:\..." for a server name
$sshOpts = @("-i", $Key, "-o", "StrictHostKeyChecking=accept-new")
try {
    tar -czf $archive bot.py quotes.py requirements.txt .env deploy/setup.sh deploy/ticker-bot.service
    if ($LASTEXITCODE) { throw "Packing the files failed" }

    Write-Host "==> Uploading to $User@$Server"
    scp @sshOpts $archive "${User}@${Server}:ticker-bot.tgz"
    if ($LASTEXITCODE) { throw "Upload failed. Check the IP address and the key file." }

    Write-Host "==> Installing on the server"
    $remote = "rm -rf ~/ticker-bot && mkdir ~/ticker-bot && tar -xzf ~/ticker-bot.tgz -C ~/ticker-bot " +
              "&& rm ~/ticker-bot.tgz && bash ~/ticker-bot/deploy/setup.sh; rc=`$?; rm -rf ~/ticker-bot; exit `$rc"
    ssh @sshOpts "${User}@${Server}" $remote
    if ($LASTEXITCODE) { throw "Setup on the server failed (see the messages above)." }
}
finally {
    Remove-Item $archive -ErrorAction SilentlyContinue  # the archive contains your .env
}
