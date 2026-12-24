# Registra (o actualiza) la tarea "Work Finder Radar": corre el ciclo del radar cada minuto.
# Cada ciclo es corto: pregunta al VPS lo pendiente, evalua con IA si hay recursos, muestra la
# ventana si hace falta. Tambien corre al iniciar sesion (1 min despues): asi lo que
# junto el VPS con la PC apagada llega en los primeros ~2 minutos. No necesita administrador.
#
# NO lo corre Claude: lo corres vos cuando quieras activar el radar.
$ErrorActionPreference = 'Stop'

$vbs = Join-Path $PSScriptRoot 'lanzar_oculto.vbs'
$py  = Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $py)) { throw "No existe $py. Corre 'uv sync' en la carpeta de work_finder primero." }
$proxima = (Get-Date).AddMinutes(1)

$accion  = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$vbs`""
$cadaMin = New-ScheduledTaskTrigger -Once -At $proxima -RepetitionInterval (New-TimeSpan -Minutes 1)
$alEntrar = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$alEntrar.Delay = 'PT1M'
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
             -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
             -Priority 7
$usuario = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName 'Work Finder Radar' -Action $accion -Trigger @($cadaMin, $alEntrar) `
    -Settings $ajustes -Principal $usuario -Force `
    -Description 'Radar de ofertas: avisa con una ventana grande cuando aparece una oferta remota de media jornada que encaja.' | Out-Null

Write-Host "Tarea 'Work Finder Radar' lista. Primer ciclo: $($proxima.ToString('HH:mm')), despues cada minuto y al iniciar sesion."
Write-Host "Para sacarla: Unregister-ScheduledTask -TaskName 'Work Finder Radar' -Confirm:`$false"
