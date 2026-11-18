[CmdletBinding()]
param(
    [ValidateSet('fixture','local')][string]$ProfileName = 'fixture',
    [string]$Checkout,
    [string]$Output = (Join-Path (Get-Location) 'booking-review.json')
)
$ErrorActionPreference = 'Stop'
$previousPath = $env:PYTHONPATH
$previousFormat = $env:CODEAGENT_TOOL_FORMAT
$temp = $null
try {
    & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)"
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or later is required.' }
    & podman info --format '{{.Host.Security.Rootless}}' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Start your Podman machine and try again.' }
    & podman image exists docker.io/library/python:3.11-alpine
    if ($LASTEXITCODE -ne 0) {
        & podman pull docker.io/library/python:3.11-alpine
        if ($LASTEXITCODE -ne 0) { throw 'Could not pull the isolated Python runner.' }
    }
    if (-not $Checkout) {
        $temp = Join-Path ([IO.Path]::GetTempPath()) ("booking-pilot-" + [Guid]::NewGuid())
        & git clone --quiet --no-checkout https://github.com/broukrutha/Ai-Calling-Agent.git $temp
        if ($LASTEXITCODE -ne 0) { throw 'Supply -Checkout with an accessible copy of Ai-Calling-Agent.' }
        & git -C $temp checkout --quiet --detach 8cd882b8ec89b20ade0267f1064c07ae97d03393
        if ($LASTEXITCODE -ne 0) { throw 'Pinned source revision is missing.' }
        $Checkout = $temp
    }
    $env:PYTHONPATH = $PSScriptRoot
    if ($ProfileName -eq 'local') { $env:CODEAGENT_TOOL_FORMAT = 'json' }
    & py -3 (Join-Path $PSScriptRoot 'pilot/run_booking.py') $Checkout --profile $ProfileName --trial --output $Output
    $result = $LASTEXITCODE
    if (Test-Path $Output) { Write-Host "Review evidence: $Output" }
    if ($result -ne 0) { throw "Pilot did not pass (exit $result)." }
} finally {
    $env:PYTHONPATH = $previousPath
    $env:CODEAGENT_TOOL_FORMAT = $previousFormat
    if ($temp -and (Test-Path $temp)) { Remove-Item -LiteralPath $temp -Recurse -Force }
}
