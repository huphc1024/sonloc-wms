param(
    [Parameter(Mandatory = $true)][string] $Registry,
    [Parameter(Mandatory = $true)][string] $Config,
    [string] $Python = "python",
    [datetime] $At = [datetime]::Today.AddHours(9)
)

$ErrorActionPreference = "Stop"
$registryPath = (Resolve-Path -LiteralPath $Registry).Path
$configPath = (Resolve-Path -LiteralPath $Config).Path
$runner = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "send-renewal-reminders.py")).Path
$pythonPath = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source

& $pythonPath $runner $registryPath --config $configPath --check-config
if ($LASTEXITCODE -ne 0) {
    throw "Reminder configuration check failed."
}

$taskName = "TP Flow - Alpha Beta Renewal Reminders"
$arguments = '"{0}" "{1}" --config "{2}" --send' -f $runner, $registryPath, $configPath
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $arguments
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
