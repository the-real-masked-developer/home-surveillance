# Installation de la vidéosurveillance sous Windows.
# Clic droit > "Exécuter avec PowerShell" (ou: powershell -ExecutionPolicy Bypass -File scripts\install-windows.ps1)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== 1/4 Environnement Python ==" -ForegroundColor Cyan
if (-not (Get-Command py -ErrorAction SilentlyContinue) -and -not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "Python est introuvable. Installez-le depuis https://www.python.org (cochez 'Add to PATH')." -ForegroundColor Red
    exit 1
}
if (-not (Test-Path ".venv")) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv } else { python -m venv .venv }
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "== 2/4 Configuration ==" -ForegroundColor Cyan
if (-not (Test-Path "config.toml")) {
    & .\.venv\Scripts\python.exe -m homesurv init
    Write-Host "Ouvrez config.toml et renseignez public_url (voir README)." -ForegroundColor Yellow
} else {
    Write-Host "config.toml existe déjà, conservé."
}

Write-Host "== 3/4 Démarrage automatique à l'ouverture de session ==" -ForegroundColor Cyan
$action = New-ScheduledTaskAction -Execute "$Root\.venv\Scripts\pythonw.exe" -Argument "-m homesurv" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "HomeSurveillance" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Vidéosurveillance webcam" -Force | Out-Null
Write-Host "Tâche planifiée 'HomeSurveillance' créée."

Write-Host "== 4/4 Pare-feu ==" -ForegroundColor Cyan
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) {
    if (-not (Get-NetFirewallRule -DisplayName "HomeSurveillance" -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -DisplayName "HomeSurveillance" -Direction Inbound -Protocol TCP -LocalPort 8000 `
            -Action Allow -Profile Private | Out-Null
    }
    Write-Host "Port 8000 autorisé (réseaux privés)."
} else {
    Write-Host "Non administrateur : au premier lancement, acceptez la demande du pare-feu Windows (réseaux privés)." -ForegroundColor Yellow
}

Start-ScheduledTask -TaskName "HomeSurveillance"
Write-Host ""
Write-Host "Terminé ! Ouvrez http://localhost:8000 sur ce PC pour vérifier." -ForegroundColor Green
Write-Host "Journal : $Root\data\logs\surveillance.log"
