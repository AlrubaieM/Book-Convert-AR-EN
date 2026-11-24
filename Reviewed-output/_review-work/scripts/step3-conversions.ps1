# Step 3, job A: run the project's uv conversion scripts on every input into Reviewed-output.
$ErrorActionPreference = 'Continue'
$env:PYTHONDONTWRITEBYTECODE = '1'
$project = 'C:\Users\rubaie\Projects\Codex-Book-Convert-Claude-Review'
$scratch = 'C:\Users\rubaie\AppData\Local\Temp\claude\92461084ad5cbe15\2ed564a9-b560-43a1-9d24-44a276b3b638\scratchpad'
$log = Join-Path $scratch 'step3-conversions.log'
Set-Location -LiteralPath $project
$out = Join-Path $project 'Reviewed-output'
$checks = Join-Path $out '_checks'
New-Item -ItemType Directory -Force $checks | Out-Null
"Step 3 conversions started $(Get-Date -Format o)" | Set-Content -LiteralPath $log -Encoding utf8

function Invoke-Step([string]$Name, [scriptblock]$Block) {
    "`n=== $Name | START $(Get-Date -Format o)" | Add-Content -LiteralPath $log -Encoding utf8
    $watch = [Diagnostics.Stopwatch]::StartNew()
    & $Block *>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $log -Encoding utf8
    $code = $LASTEXITCODE
    "=== $Name | EXIT $code | $([math]::Round($watch.Elapsed.TotalSeconds,1)) s" | Add-Content -LiteralPath $log -Encoding utf8
}

# Select inputs by SHA-256 so Arabic filenames never need to be typed.
$byHash = @{}
Get-ChildItem -LiteralPath (Join-Path $project 'input') -File | ForEach-Object {
    $byHash[(Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower()] = $_.FullName
}
$judicial = $byHash['596b63cc47fa0c3f017e58c91a66638d62ab768aae9172642748126332eaac1b']
$types    = $byHash['7132d01f6000050d52880ba4d5f3c083db84fe08290e575a3b1acf1631e76513']
$moral    = $byHash['fd3900d351c2f4f614b10f52ff61d1e0bef2ebc669c5a0638f9337838787b9fc']
$docx     = $byHash['b09b2d62e4e7bf2231544ce7b97310dcd96f88ca2a371fd19291b089df741baa']
$md       = $byHash['b9edc9afca564ee0eb60b1843698a77f85e700f50f157f434e9ae2c7ac897131']
"inputs: judicial=$judicial | types=$types | moral=$moral | docx=$docx | md=$md" | Add-Content -LiteralPath $log -Encoding utf8

$tMoral = 'Compensation for Moral Damage under the Civil Transactions Law'
$tJudicial = 'Judicial Protection for Injured Parties in Saudi Administrative Justice'
$tTypes = 'Types of Administrative Decisions and Criteria for Distinguishing Them'

Invoke-Step 'convert-text.py direct (expect refusal: no --output option, output/ exists)' {
    uv run scripts/convert-text.py $docx --title-en 'Islamic Legal Maxims'
}
Invoke-Step 'convert.py moral-damage' {
    uv run scripts/convert.py $moral --title-en $tMoral --output (Join-Path $out $tMoral)
}
Invoke-Step 'convert.py moral-damage run 2 (determinism)' {
    uv run scripts/convert.py $moral --title-en $tMoral --output (Join-Path $checks 'determinism-moral-run2')
}
Invoke-Step 'convert.py judicial (trimmed input)' {
    uv run scripts/convert.py $judicial --title-en $tJudicial --output (Join-Path $out $tJudicial)
}
Invoke-Step 'apply-review.py stale review on new judicial draft (expect hash refusal)' {
    uv run scripts/apply-review.py (Join-Path $out $tJudicial) --review (Join-Path $project 'work\reports\uv-six-pdf-review-3.yaml') --output (Join-Path $checks 'apply-review-stale')
}
Invoke-Step 'convert.py types (scanned)' {
    uv run scripts/convert.py $types --title-en $tTypes --output (Join-Path $out $tTypes)
}
Invoke-Step 'convert-text docx with heading pattern (wrapper)' {
    uv run (Join-Path $scratch 'run_convert_text.py') $project $docx 'Islamic Legal Maxims' $out maxims
}
Invoke-Step 'convert-text docx WITHOUT heading pattern (wrapper)' {
    uv run (Join-Path $scratch 'run_convert_text.py') $project $docx 'Islamic Legal Maxims' (Join-Path $checks 'docx-no-heading-pattern')
}
Invoke-Step 'convert-text md (wrapper)' {
    uv run (Join-Path $scratch 'run_convert_text.py') $project $md 'Verses on Injustice' $out
}
"`nStep 3 conversions finished $(Get-Date -Format o)" | Add-Content -LiteralPath $log -Encoding utf8
