# Run from the installed project root with Ollama already serving the selected model.
$ErrorActionPreference = 'Stop'
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$run = Start-Process -FilePath $python -ArgumentList @('bench/run.py','--profile','local','--variant','paired','--trials','3','--output','results/local.json') -NoNewWindow -PassThru
$peak = 0L
do {
    $sample = (Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue | Measure-Object -Property WorkingSet64 -Sum).Sum
    $peak = [Math]::Max([long]$peak, [long]$sample)
    Start-Sleep -Milliseconds 500
    $run.Refresh()
} until ($run.HasExited)
if ($run.ExitCode -ne 0) { throw "Benchmark exited with code $($run.ExitCode)" }
$result = Get-Content -Raw results/local.json | ConvertFrom-Json
if ($peak -gt 0) { $result.peak_model_memory_bytes = $peak }
$result | ConvertTo-Json -Depth 20 | Set-Content -Encoding utf8 results/local.json
