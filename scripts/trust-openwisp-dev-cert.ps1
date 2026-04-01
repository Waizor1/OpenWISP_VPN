$ErrorActionPreference = 'Stop'

$containerId = docker compose ps -q nginx
if (-not $containerId) {
    throw 'The nginx container is not running. Start the stack first with docker compose up -d.'
}

$tempCertPath = Join-Path $env:TEMP 'openwisp-dev-root-ca.crt'
docker cp "${containerId}:/etc/letsencrypt/dev-ca/openwisp-dev-root-ca.crt.pem" $tempCertPath | Out-Null

if (-not (Test-Path $tempCertPath)) {
    throw 'The OpenWISP development root CA was not found in the nginx container.'
}

$certificate = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($tempCertPath)
$storePath = 'Cert:\CurrentUser\Root'
$existingCertificates = Get-ChildItem -Path $storePath | Where-Object {
    $_.Subject -eq $certificate.Subject
}

foreach ($existing in $existingCertificates) {
    if ($existing.Thumbprint -ne $certificate.Thumbprint) {
        certutil -user -delstore Root $existing.Thumbprint | Out-Null
    }
}

certutil -user -addstore Root $tempCertPath | Out-Null
Write-Host 'OpenWISP development root CA is trusted in CurrentUser\\Root.'

Write-Host "Subject: $($certificate.Subject)"
Write-Host "Thumbprint: $($certificate.Thumbprint)"
Write-Host 'You can now open https://dashboard.openwisp.org/ and https://api.openwisp.org/ in a normal browser session.'
