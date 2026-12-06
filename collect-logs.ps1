$ErrorActionPreference = 'Stop'

function Add-ReportLine {
    param([string]$Text)
    $script:report.Add($Text)
}

try {
    $root = $PSScriptRoot
    $exe = Join-Path $root 'bin\larp.exe'

    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        throw "Cannot find bin\larp.exe. Keep collect-logs.cmd and collect-logs.ps1 in the Larp folder next to the bin folder."
    }

    $zipDirs = @((Join-Path $root 'logs'), $root)
    $before = @{}
    foreach ($directory in $zipDirs) {
        if (Test-Path -LiteralPath $directory -PathType Container) {
            Get-ChildItem -LiteralPath $directory -Filter 'larp-logs-*.zip' -File -ErrorAction SilentlyContinue |
                ForEach-Object {
                    $before[$_.FullName] = '{0}/{1}' -f $_.LastWriteTimeUtc.Ticks, $_.Length
                }
        }
    }

    Write-Host 'Collecting Larp logs and settings...'
    $zipOutput = @(& $exe zip-logs 2>&1)
    $zipExitCode = $LASTEXITCODE
    foreach ($line in $zipOutput) {
        Write-Host $line
    }
    if ($zipExitCode -ne 0) {
        throw "larp.exe zip-logs failed with exit code $zipExitCode."
    }

    # Do not parse the path from zip-logs output: Windows PowerShell 5.1 decodes
    # native stdout with the OEM code page, so a non-ASCII folder name becomes
    # mojibake and Test-Path can miss the archive. Snapshot the archive set
    # before/after instead; a future-dated archive that already existed is
    # unchanged and is therefore not selected.
    $zipCandidates = @()
    foreach ($directory in $zipDirs) {
        if (Test-Path -LiteralPath $directory -PathType Container) {
            $zipCandidates += @(Get-ChildItem -LiteralPath $directory -Filter 'larp-logs-*.zip' -File -ErrorAction SilentlyContinue |
                Where-Object {
                    $stamp = '{0}/{1}' -f $_.LastWriteTimeUtc.Ticks, $_.Length
                    -not $before.ContainsKey($_.FullName) -or $before[$_.FullName] -ne $stamp
                })
        }
    }
    if ($zipCandidates.Count -eq 0) {
        throw 'larp.exe completed, but did not create a new or changed diagnostic archive.'
    }
    $zip = $zipCandidates | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1

    $script:report = New-Object 'System.Collections.Generic.List[string]'
    Add-ReportLine 'Larp diagnostic report'
    Add-ReportLine ('Generated (UTC): {0}' -f [DateTime]::UtcNow.ToString('yyyy-MM-dd HH:mm:ss'))
    Add-ReportLine ''

    Add-ReportLine 'Windows'
    try {
        $os = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
        Add-ReportLine ('Edition: {0}' -f $os.Caption)
        Add-ReportLine ('Version: {0}; build: {1}; architecture: {2}' -f $os.Version, $os.BuildNumber, $os.OSArchitecture)
    }
    catch {
        Add-ReportLine 'OS details: unavailable'
    }

    Add-ReportLine ''
    Add-ReportLine 'CPU'
    try {
        $processors = @(Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop)
        $cpuNames = ($processors | Select-Object -ExpandProperty Name -Unique) -join '; '
        $cores = ($processors | Measure-Object -Property NumberOfCores -Sum).Sum
        $threads = ($processors | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum
        Add-ReportLine ('Model: {0}' -f $cpuNames)
        Add-ReportLine ('Cores: {0}; logical processors: {1}' -f $cores, $threads)
    }
    catch {
        Add-ReportLine 'CPU details: unavailable'
    }

    Add-ReportLine ''
    Add-ReportLine 'Memory'
    try {
        $computer = Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop
        Add-ReportLine ('Installed RAM: {0} GB' -f [Math]::Round($computer.TotalPhysicalMemory / 1GB, 1))
    }
    catch {
        Add-ReportLine 'RAM details: unavailable'
    }

    Add-ReportLine ''
    Add-ReportLine 'Graphics'
    try {
        $adapters = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop | Where-Object { $_.Name })
        if ($adapters.Count -eq 0) {
            Add-ReportLine 'Display adapters: none reported'
        }
        foreach ($adapter in $adapters) {
            $driver = if ($adapter.DriverVersion) { $adapter.DriverVersion } else { 'unknown' }
            Add-ReportLine ('Adapter: {0}; driver: {1}' -f $adapter.Name, $driver)
        }
    }
    catch {
        Add-ReportLine 'Display adapter details: unavailable'
    }

    try {
        $directX = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\DirectX' -Name Version -ErrorAction Stop).Version
        Add-ReportLine ('DirectX registry version: {0}' -f $directX)
    }
    catch {
        Add-ReportLine 'DirectX registry version: unavailable'
    }

    Add-ReportLine ''
    Add-ReportLine 'Privacy: this report intentionally excludes the computer name, Windows account name, user paths, serial numbers, network addresses, and environment variables.'
    Add-ReportLine 'Review the archive before sharing it.'

    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::Open(
        $zip.FullName,
        [System.IO.Compression.ZipArchiveMode]::Update
    )
    try {
        $existing = $archive.GetEntry('system-info.txt')
        if ($existing) {
            $existing.Delete()
        }

        $entry = $archive.CreateEntry(
            'system-info.txt',
            [System.IO.Compression.CompressionLevel]::Optimal
        )
        $stream = $entry.Open()
        $encoding = New-Object System.Text.UTF8Encoding($false)
        $writer = New-Object System.IO.StreamWriter($stream, $encoding)
        try {
            $writer.WriteLine(($script:report -join [Environment]::NewLine))
        }
        finally {
            $writer.Dispose()
        }
    }
    finally {
        $archive.Dispose()
    }

    Write-Host ''
    Write-Host ('Diagnostic archive ready: {0}' -f $zip.FullName) -ForegroundColor Green
    Write-Host 'The ZIP contains game logs/settings and system-info.txt.'
    Write-Host 'Review its contents, then attach it to your GitHub issue.'
    exit 0
}
catch {
    Write-Host ('[ERROR] {0}' -f $_.Exception.Message) -ForegroundColor Red
    exit 1
}
