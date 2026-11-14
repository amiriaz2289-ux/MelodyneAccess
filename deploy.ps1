# Developer install: copies addon\ into the running NVDA's add-ons folder and restarts NVDA.
# For normal installation use dist\melodyneAccess-<version>.nvda-addon instead.
$src = Join-Path $PSScriptRoot "addon"
$dst = Join-Path $env:APPDATA "nvda\addons\melodyneAccess"
Get-ChildItem $src -Recurse -File | Where-Object { $_.FullName -notmatch '\\__pycache__\\' } | ForEach-Object {
    $target = Join-Path $dst $_.FullName.Substring($src.Length + 1)
    New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
    Copy-Item $_.FullName $target -Force
}
Get-ChildItem $dst -Recurse -Directory -Filter __pycache__ | ForEach-Object { Remove-Item $_.FullName -Recurse -Force }
$debug = Join-Path $env:APPDATA "nvda\melodyneAccess-debug"
if (Test-Path (Join-Path $debug "speech.log")) { "--- restart $(Get-Date -Format HH:mm:ss)" | Add-Content (Join-Path $debug "speech.log") }
& "C:\Program Files\NVDA\nvda.exe" -r
