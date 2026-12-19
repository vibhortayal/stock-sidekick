# One-time setup (Windows PowerShell): makes .venv (Python 3.12), installs the pinned packages,
# runs the tests, then asks for the model, the API key and the SEC contact.
# Run from the repo folder:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "First install uv (one line), open a new PowerShell window, and run this script again:"
    Write-Host '  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
    exit 1
}
$py = ".venv\Scripts\python.exe"
uv venv --python 3.12 --allow-existing .venv; if ($LASTEXITCODE) { exit $LASTEXITCODE }
uv pip sync --python $py --require-hashes requirements.lock; if ($LASTEXITCODE) { exit $LASTEXITCODE }
uv pip install --python $py --no-deps -e .; if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $py -m pytest -q; if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $py -m sidekick setup
