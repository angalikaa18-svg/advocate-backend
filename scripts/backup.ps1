$ErrorActionPreference = "Stop"

$BackupDir = Join-Path $PSScriptRoot "..\backups"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null

$DbUrl = $env:DATABASE_URL
if (-not $DbUrl) {
    $EnvFile = Join-Path $PSScriptRoot "..\.env"
    if (Test-Path $EnvFile) {
        $Line = Get-Content $EnvFile | Where-Object { $_ -match "^DATABASE_URL=" } | Select-Object -First 1
        if ($Line) { $DbUrl = ($Line -split "=", 2)[1].Trim() }
    }
}
if (-not $DbUrl) { throw "DATABASE_URL not set." }

$PgUrl = $DbUrl -replace "^postgresql\+psycopg2://", "postgresql://"
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$OutFile = Join-Path $BackupDir "backup_$Stamp.sql"

pg_dump $PgUrl -f $OutFile
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed." }

Get-ChildItem -Path $BackupDir -Filter "*.sql" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip 7 |
    Remove-Item -Force

Write-Host "Backup saved: $OutFile"
