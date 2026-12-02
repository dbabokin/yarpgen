$ErrorActionPreference = 'Stop'
$installer = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer"
$vswhere = Join-Path $installer 'vswhere.exe'
$instance = & $vswhere -latest -prerelease -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $instance) { throw "Missing C++ installation" }
function Get-NewToolset {
    @(Get-ChildItem "$instance\VC\Tools\MSVC" -Directory |
      Where-Object { ([version]$_.Name).Minor -ge 53 -and (Test-Path "$($_.FullName)\bin\Hostx64\x64\cl.exe") })
}
$existing = Get-NewToolset
if ($existing) {
    Write-Host "Already installed: $($existing.Name)"
} else {
    Write-Host "Adding Microsoft's optional x64 preview to $instance"
    $argList = 'modify --installPath "{0}" --add Microsoft.VisualStudio.Component.VC.Preview.Tools.x86.x64 --quiet --norestart' -f $instance
    $proc = Start-Process -FilePath (Join-Path $installer 'setup.exe') -ArgumentList $argList -Wait -PassThru
    if ($proc.ExitCode -notin @(0, 3010)) {
        Get-ChildItem "$env:TEMP\dd_setup*errors.log" -ErrorAction SilentlyContinue |
          Sort-Object LastWriteTime -Descending | Select-Object -First 1 | Get-Content -Tail 50
        throw "VS setup exited $($proc.ExitCode)"
    }
    if (-not (Get-NewToolset)) { throw "VS setup did not install a 14.53 or later x64 compiler" }
}
