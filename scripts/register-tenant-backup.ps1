param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z][a-z0-9_]{1,30}$')][string] $Tenant,
    [Parameter(Mandatory = $true)][string] $Registry,
    [Parameter(Mandatory = $true)][string] $Config,
    [Parameter(Mandatory = $true)][string] $Destination,
    [Parameter(Mandatory = $true)][string] $PgBin,
    [string] $Python = "python",
    [datetime] $At = [datetime]::Today.AddHours(2),
    [switch] $Interactive
)

$ErrorActionPreference = "Stop"
$registryPath = (Resolve-Path -LiteralPath $Registry).Path
$configPath = (Resolve-Path -LiteralPath $Config).Path
$backupPath = Join-Path (Resolve-Path -LiteralPath $Destination).Path "."
$pgPath = Join-Path (Resolve-Path -LiteralPath $PgBin).Path "."
$runner = Join-Path $PSScriptRoot "backup-wms-tenant.py"
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
$arguments = '-B -u "{0}" {1} --registry "{2}" --config "{3}" --destination "{4}" --pg-bin "{5}"' -f `
    $runner, $Tenant, $registryPath, $configPath, $backupPath, $pgPath
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments -WorkingDirectory $PSScriptRoot
$trigger = @(
    (New-ScheduledTaskTrigger -Daily -At $At),
    (New-ScheduledTaskTrigger -Daily -At $At.AddHours(12))
)
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$logonType = if ($Interactive) { "Interactive" } else { "S4U" }
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType $logonType -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "TP Flow - Backup - $Tenant" -Action $action -Trigger $trigger -Principal $principal -Settings $settings
