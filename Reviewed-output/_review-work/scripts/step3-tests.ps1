# Step 3, job B: project unit tests and the strict-route fixture (in a copied root, so Codex's
# work/fixture-results, work/staging and work/session evidence is not overwritten).
$ErrorActionPreference = 'Continue'
$env:PYTHONDONTWRITEBYTECODE = '1'
$project = 'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review'
$scratch = 'C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad'
$log = Join-Path $scratch 'step3-tests.log'
Set-Location -LiteralPath $project
$uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
$py = Join-Path $project '.venv\Scripts\python.exe'
"Step 3 tests started $(Get-Date -Format o)" | Set-Content -LiteralPath $log -Encoding utf8

function Invoke-BookPython { & $uv run --no-project --no-managed-python --no-python-downloads --no-sync --python $py @args }
function Invoke-Step([string]$Name, [scriptblock]$Block) {
    "`n=== $Name | START $(Get-Date -Format o)" | Add-Content -LiteralPath $log -Encoding utf8
    $watch = [Diagnostics.Stopwatch]::StartNew()
    & $Block *>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $log -Encoding utf8
    $code = $LASTEXITCODE
    "=== $Name | EXIT $code | $([math]::Round($watch.Elapsed.TotalSeconds,1)) s" | Add-Content -LiteralPath $log -Encoding utf8
}

Invoke-Step 'unit tests (default suite, README template)' {
    Invoke-BookPython -m unittest discover -s tests -v
}

$fixtureRoot = Join-Path $project 'Reviewed-output\_checks\strict-route-fixture-root'
New-Item -ItemType Directory -Force (Join-Path $fixtureRoot 'tests'), (Join-Path $fixtureRoot 'work') | Out-Null
Copy-Item -LiteralPath (Join-Path $project 'tests\fixtures') -Destination (Join-Path $fixtureRoot 'tests') -Recurse -Force
Copy-Item -LiteralPath (Join-Path $project 'work\renders') -Destination (Join-Path $fixtureRoot 'work') -Recurse -Force
Invoke-Step 'pipeline.py fixture (strict v17 route, moral-damage sample, copied root)' {
    Invoke-BookPython scripts/pipeline.py fixture --root $fixtureRoot
}
"`nStep 3 tests finished $(Get-Date -Format o)" | Add-Content -LiteralPath $log -Encoding utf8
