param(
    [ValidateSet("app","test","check","demo","setup-ocr")]
    [string]$Task = "app"
)
$ErrorActionPreference="Stop"
Push-Location $PSScriptRoot
try {
    switch ($Task) {
        "app" { uv run --locked --python 3.11 streamlit run app.py --server.address=127.0.0.1 }
        "test" { uv run --locked --python 3.11 pytest -W error }
        "check" {
            uv run --locked --python 3.11 ruff check .
            if ($LASTEXITCODE -ne 0) { throw "Lint failed." }
            uv run --locked --python 3.11 ruff format --check .
        }
        "demo" {
            foreach ($project in "debate","inflation","insiders","rings","calls") {
                $result = uv run --locked --python 3.11 finance-lab $project
                if ($LASTEXITCODE -ne 0) { throw "$project failed." }
                $report = $result | ConvertFrom-Json
                switch ($project) {
                    "debate" { Write-Output "AAPL debate winner  $($report.debate.judge.winner)" }
                    "inflation" { Write-Output "Sample basket change  $([Math]::Round($report.rate,2))%" }
                    "insiders" { Write-Output "Historical clusters  $($report.count)" }
                    "rings" { Write-Output "Synthetic transfer loops  $($report.loops.Count)" }
                    "calls" { Write-Output "Next-session directional matches  $($report.correct) of $($report.n)" }
                }
            }
        }
        "setup-ocr" { uv run --locked --python 3.11 --extra ocr finance-lab setup-ocr }
    }
    if ($LASTEXITCODE -ne 0) { throw "Finance Lab exited with code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
