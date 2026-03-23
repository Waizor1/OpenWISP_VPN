$principal = New-Object Security.Principal.WindowsPrincipal(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)

if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this script from an elevated PowerShell window.'
}

$hostsPath = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
$entry = '127.0.0.1 dashboard.openwisp.org api.openwisp.org openvpn.openwisp.org'
$content = Get-Content $hostsPath -ErrorAction Stop

if ($content -contains $entry) {
    Write-Host 'Hosts entry already exists.'
    exit 0
}

Add-Content -Path $hostsPath -Value "`r`n$entry`r`n"
Write-Host 'Added OpenWISP hostnames to the Windows hosts file.'
