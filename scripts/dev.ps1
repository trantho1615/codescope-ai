# Developer task runner for Windows PowerShell. Linux/WSL2 equivalent: scripts/dev.sh
param(
    [ValidateSet('dev-up','dev-down','observability','migrate','lint','test','benchmark','demo','smoke')][string]$Task = 'test',
    [string]$Arg = ''
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        if ($line -match '^([A-Z_]+)=(.*)$') { [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim("'"), 'Process') }
    }
}
$py = './.venv/Scripts/python.exe'
function Invoke-Checked([scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE" }
}
switch ($Task) {
    'dev-up' { Invoke-Checked { docker compose up -d --build --wait } }
    'dev-down' { Invoke-Checked { docker compose down } }
    'observability' { $env:OTLP_TRACES_ENDPOINT = 'http://tempo:4318/v1/traces'; Invoke-Checked { docker compose --profile observability up -d } }
    'migrate' { Invoke-Checked { docker compose up -d --wait postgres backend } }
    'lint' {
        Invoke-Checked { & $py -m ruff check analyzer benchmark scripts }
        Invoke-Checked { & $py -m ruff format --check analyzer benchmark/run_benchmark.py benchmark/run_llm.py benchmark/measure_scale.py benchmark/labeling scripts }
        Push-Location frontend; try { Invoke-Checked { npm run lint }; Invoke-Checked { npm run typecheck } } finally { Pop-Location }
    }
    'test' {
        Invoke-Checked { docker compose up -d --wait postgres rabbitmq }
        Invoke-Checked { & ./scripts/prepare-test-broker.ps1 }
        Invoke-Checked { mvn -B verify -Pintegration }
        # CI fails when these generated files are stale: commit what they change.
        Invoke-Checked { & $py benchmark/labeling/inventory_labels.py }
        Invoke-Checked { & $py benchmark/labeling/billing_labels.py }
        Invoke-Checked { & $py scripts/generate_contract_examples.py }
        Invoke-Checked { & $py benchmark/run_benchmark.py --jobs 4 }
        $env:CONTRACT_INTEGRATION = 'true'
        Push-Location analyzer; try { Invoke-Checked { & ".$py" -m pytest -q --cov=app --cov-fail-under=80 } } finally { Pop-Location }
        Push-Location frontend; try { Invoke-Checked { npm test } } finally { Pop-Location }
    }
    'benchmark' { Invoke-Checked { & $py benchmark/run_benchmark.py --jobs 4 } }
    'demo' { if ($Arg) { Invoke-Checked { & $py scripts/demo.py $Arg } } else { Invoke-Checked { & $py scripts/demo.py } } }
    'smoke' { if ($Arg) { Invoke-Checked { & $py scripts/smoke.py $Arg } } else { Invoke-Checked { & $py scripts/smoke.py } } }
}
