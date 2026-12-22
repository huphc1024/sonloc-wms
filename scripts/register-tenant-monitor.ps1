param(
    [Parameter(Mandatory = $true)][string] $Registry,
    [Parameter(Mandatory = $true)][string] $ProvisionRoot,
    [string] $Python = "python",
    [string] $TaskName = "TP Flow - Tenant Monitoring",
    [switch] $Interactive
)

$ErrorActionPreference = "Stop"
$registryPath = (Resolve-Path -LiteralPath $Registry).Path
$provisionPath = (Resolve-Path -LiteralPath $ProvisionRoot).Path
$runner = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "check-wms-tenants.py")).Path
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source

& $pythonPath $runner --registry $registryPath --root $provisionPath --check-config
if ($LASTEXITCODE -ne 0) {
    throw "Tenant monitor configuration check failed."
}

$arguments = '-B -u "{0}" --registry "{1}" --root "{2}"' -f $runner, $registryPath, (Join-Path $provisionPath ".")
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15)
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$logonType = if ($Interactive) { "Interactive" } else { "S4U" }
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType $logonType -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
