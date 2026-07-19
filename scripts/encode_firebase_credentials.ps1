param(
    [Parameter(Mandatory = $true)]
    [string]$ServiceAccountJson
)

$resolved = Resolve-Path $ServiceAccountJson -ErrorAction Stop
$bytes = [System.IO.File]::ReadAllBytes($resolved)
$encoded = [Convert]::ToBase64String($bytes)
Set-Clipboard -Value $encoded

Write-Host "Firebase service-account JSON encoded successfully."
Write-Host "The base64 value is now in your clipboard."
Write-Host "Paste it into the backend .env as FIREBASE_CREDENTIALS_BASE64=<value>."
