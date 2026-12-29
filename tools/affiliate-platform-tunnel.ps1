[CmdletBinding()]
param(
    [switch]$Close,
    [switch]$InstallShortcut
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$SshHost = 'abedallahj@affiliate-server.local'
$UiPort = 13000
$ApiPort = 8000
$UiUrl = "http://127.0.0.1:$UiPort/login"
$ApiHealthUrl = "http://127.0.0.1:$ApiPort/health"
$StateDirectory = Join-Path $env:LOCALAPPDATA 'AffiliatePlatform'
$StateFile = Join-Path $StateDirectory 'tunnel.json'
$ErrorFile = Join-Path $StateDirectory 'tunnel.stderr.log'
$LauncherPath = (Resolve-Path -LiteralPath $PSCommandPath).Path
$ForwardUi = "-L $UiPort`:127.0.0.1`:3000"
$ForwardApi = "-L $ApiPort`:127.0.0.1`:8000"

function Fail([string]$Message) {
    throw $Message
}

function Get-SshPath {
    $command = Get-Command ssh.exe -ErrorAction SilentlyContinue
    if ($null -eq $command) {
        Fail 'ssh.exe was not found in PATH. Install or enable the Windows OpenSSH client.'
    }
    return $command.Source
}

function Test-HttpEndpoint([string]$Uri) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri -TimeoutSec 5 -ErrorAction Stop
        return ([int]$response.StatusCode -ge 200 -and [int]$response.StatusCode -lt 400)
    } catch {
        return $false
    }
}

function Get-SshProcesses {
    try {
        $processes = @(Get-CimInstance Win32_Process -Filter "Name = 'ssh.exe'" -ErrorAction Stop | Where-Object {
            $line = [string]$_.CommandLine
            $line.Contains($SshHost) -and
            $line.Contains($ForwardUi) -and
            $line.Contains($ForwardApi) -and
            $line.Contains(' -N ')
        })
        return $processes
    } catch {
        # Some Windows policies deny WMI command-line inspection. The fallback
        # is intentionally less permissive: endpoint success is accepted only
        # when one ssh.exe PID owns both forwarded listening ports.
        return @(
            Get-Process -Name ssh -ErrorAction SilentlyContinue | ForEach-Object {
                [pscustomobject]@{ ProcessId = [int]$_.Id; CommandLine = '' }
            }
        )
    }
}

function Test-ManagedSshProcess([int]$ProcessId) {
    return @(
        Get-SshProcesses | Where-Object { [int]$_.ProcessId -eq $ProcessId }
    ).Count -eq 1
}

function Test-WorkingTunnel {
    $sshProcesses = @(Get-SshProcesses)
    if ($sshProcesses.Count -eq 0 -or !(Test-HttpEndpoint $UiUrl) -or !(Test-HttpEndpoint $ApiHealthUrl)) {
        return $false
    }
    $owners = @(Get-PortOwners)
    if ($owners.Count -ne 2 -or (@($owners | Select-Object -ExpandProperty ProcessId -Unique)).Count -ne 1) {
        return $false
    }
    $ownerId = [int]$owners[0].ProcessId
    return @($sshProcesses | Where-Object { [int]$_.ProcessId -eq $ownerId }).Count -eq 1
}

function Get-PortOwners {
    $owners = @()
    foreach ($port in @($UiPort, $ApiPort)) {
        try {
            $connections = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction Stop)
        } catch {
            $connections = @()
        }
        foreach ($connection in $connections) {
            $owners += [pscustomobject]@{
                Port = $port
                ProcessId = [int]$connection.OwningProcess
            }
        }
    }
    if ($owners.Count -eq 0) {
        foreach ($line in @(netstat -ano -p TCP 2>$null)) {
            if ($line -match '^\s*TCP\s+\S+:(?<port>\d+)\s+\S+\s+LISTENING\s+(?<pid>\d+)\s*$') {
                $port = [int]$Matches.port
                if ($port -eq $UiPort -or $port -eq $ApiPort) {
                    $owners += [pscustomobject]@{
                        Port = $port
                        ProcessId = [int]$Matches.pid
                    }
                }
            }
        }
    }
    return $owners | Sort-Object Port, ProcessId -Unique
}

function Show-PortConflict($Owners) {
    foreach ($owner in $Owners) {
        $name = 'unknown'
        try {
            $process = Get-Process -Id $owner.ProcessId -ErrorAction Stop
            $name = $process.ProcessName
        } catch { }
        Write-Warning (("Local port {0} is already listening (PID {1}, process {2}). " +
            'Close that application or choose a separate approved tunnel; no process was terminated.') -f
            $owner.Port, $owner.ProcessId, $name)
    }
}

function Save-TunnelState([int]$ProcessId) {
    New-Item -ItemType Directory -Path $StateDirectory -Force | Out-Null
    [pscustomobject]@{
        ProcessId = $ProcessId
        Host = $SshHost
        UiPort = $UiPort
        ApiPort = $ApiPort
    } | ConvertTo-Json | Set-Content -LiteralPath $StateFile -Encoding ASCII
}

function Remove-TunnelState {
    if (Test-Path -LiteralPath $StateFile) {
        Remove-Item -LiteralPath $StateFile -Force
    }
}

function Close-Tunnel {
    $processIds = @()
    if (Test-Path -LiteralPath $StateFile) {
        try {
            $state = Get-Content -Raw -LiteralPath $StateFile | ConvertFrom-Json
            if ($null -ne $state.ProcessId -and (Test-ManagedSshProcess ([int]$state.ProcessId))) {
                $processIds += [int]$state.ProcessId
            }
        } catch {
            Write-Warning 'The launcher state file was unreadable; only exact matching SSH processes will be considered.'
        }
    }
    $processIds += @(Get-SshProcesses | ForEach-Object { [int]$_.ProcessId })
    $processIds = @($processIds | Sort-Object -Unique)
    foreach ($processId in $processIds) {
        Stop-Process -Id $processId -Force -ErrorAction Stop
        Write-Host ("Closed Affiliate Platform tunnel (PID {0})." -f $processId)
    }
    Remove-TunnelState
    if ($processIds.Count -eq 0) {
        Write-Host 'No matching Affiliate Platform tunnel was running.'
    }
}

function Install-DesktopShortcut {
    $scriptPath = $LauncherPath
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($desktop) -or !(Test-Path -LiteralPath $desktop)) {
        Fail 'The Windows Desktop folder could not be resolved.'
    }
    $shortcutPath = Join-Path $desktop 'Affiliate Platform.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = Join-Path $PSHOME 'powershell.exe'
    $shortcut.Arguments = ('-NoProfile -ExecutionPolicy Bypass -File "{0}"' -f $scriptPath)
    $shortcut.WorkingDirectory = Split-Path -Parent $scriptPath
    $shortcut.Description = 'Open the Affiliate Platform through the secure SSH tunnel.'
    $shortcut.Save()
    Write-Host ("Created {0}" -f $shortcutPath)
}

if ($Close -and $InstallShortcut) {
    Fail 'Use -Close or -InstallShortcut, not both.'
}

if ($Close) {
    Close-Tunnel
    exit 0
}

if ($InstallShortcut) {
    Install-DesktopShortcut
    exit 0
}

if (Test-WorkingTunnel) {
    Write-Host 'A verified Affiliate Platform tunnel is already running; reusing it.'
    Start-Process $UiUrl
    exit 0
}

$owners = @(Get-PortOwners)
if ($owners.Count -gt 0) {
    Show-PortConflict $owners
    Fail 'The required local tunnel port is unavailable; no unrelated process was changed.'
}

$ssh = Get-SshPath
New-Item -ItemType Directory -Path $StateDirectory -Force | Out-Null
if (Test-Path -LiteralPath $ErrorFile) {
    Remove-Item -LiteralPath $ErrorFile -Force
}
$arguments = @(
    '-4', '-N',
    '-o', 'BatchMode=yes',
    '-o', 'ExitOnForwardFailure=yes',
    $ForwardUi,
    $ForwardApi,
    $SshHost
)
$tunnel = Start-Process -FilePath $ssh -ArgumentList $arguments -WorkingDirectory $StateDirectory `
    -RedirectStandardError $ErrorFile -WindowStyle Hidden -PassThru

$deadline = (Get-Date).AddSeconds(20)
$ready = $false
while ((Get-Date) -lt $deadline) {
    $tunnel.Refresh()
    if ($tunnel.HasExited) {
        $detail = if (Test-Path -LiteralPath $ErrorFile) { (Get-Content -Raw -LiteralPath $ErrorFile).Trim() } else { '' }
        if ([string]::IsNullOrWhiteSpace($detail)) { $detail = 'ssh.exe exited before the tunnel became ready.' }
        Fail $detail
    }
    if (Test-WorkingTunnel) {
        $ready = $true
        break
    }
    Start-Sleep -Milliseconds 500
}

if (!$ready) {
    if (Test-ManagedSshProcess $tunnel.Id) {
        Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue
    }
    $detail = if (Test-Path -LiteralPath $ErrorFile) { (Get-Content -Raw -LiteralPath $ErrorFile).Trim() } else { '' }
    if ([string]::IsNullOrWhiteSpace($detail)) { $detail = 'The forwarded UI and API health endpoints did not become ready within 20 seconds.' }
    Fail $detail
}

Save-TunnelState $tunnel.Id
if (Test-Path -LiteralPath $ErrorFile) {
    Remove-Item -LiteralPath $ErrorFile -Force
}
Write-Host ("Affiliate Platform tunnel is ready (PID {0})." -f $tunnel.Id)
Write-Host ("Opening {0}" -f $UiUrl)
Start-Process $UiUrl
