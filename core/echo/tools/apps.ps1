# Installed programs for Echo's open_app: name -> how to start it, as JSON (UTF-8).
#   - Windows' Start-menu list, Store apps included (Bloc de notas, Calculadora...): started through shell:AppsFolder
#   - programs without a Start-menu entry (Steam...): their executable, from «Add or remove programs»
[Console]::OutputEncoding = [Text.Encoding]::UTF8

$start = Get-StartApps | ForEach-Object { @{ n = $_.Name; p = "shell:AppsFolder\" + $_.AppID } }

$keys = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'
$installed = Get-ItemProperty $keys -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -and $_.DisplayIcon -and -not $_.SystemComponent } |
    ForEach-Object { @{ n = $_.DisplayName; p = (($_.DisplayIcon -replace ',.*$', '') -replace '"', '') } }

@($start) + @($installed) | ConvertTo-Json -Compress
