# Supprime le démarrage automatique (les enregistrements sont conservés).
Stop-ScheduledTask -TaskName "HomeSurveillance" -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "HomeSurveillance" -Confirm:$false -ErrorAction SilentlyContinue
Get-NetFirewallRule -DisplayName "HomeSurveillance" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Write-Host "Démarrage automatique supprimé."
