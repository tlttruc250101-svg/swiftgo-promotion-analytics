# Creates a project virtual environment and installs requirements (Windows PowerShell).
# Run from the PROJECT folder (the one containing config.yaml):   .\setup_env.ps1
# If scripts are blocked:   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

if (-not (Test-Path "requirements.txt")) {
    Fail "requirements.txt not found in $(Get-Location). cd to the project folder first."
}

# Prefer the 'py' launcher; plain 'python' may be the Microsoft Store stub.
$launcher = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }

if (-not (Test-Path ".venv")) {
    Write-Host "Creating .venv with '$launcher' ..."
    & $launcher -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Fail "venv creation failed. Try: $launcher -m ensurepip --upgrade   (or reinstall Python from python.org with pip enabled)"
    }
}

$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Fail ".venv exists but $py is missing. Delete the .venv folder and rerun." }

& $py -m ensurepip --upgrade | Out-Null          # harmless if pip is already there
& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { Fail "could not upgrade pip" }
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "package install failed (see messages above)" }

Write-Host ""
Write-Host "Verifying imports ..."
& $py -c "import yaml, numpy, pandas; print('OK: pyyaml', yaml.__version__, '| numpy', numpy.__version__, '| pandas', pandas.__version__)"
if ($LASTEXITCODE -ne 0) { Fail "imports failed" }

Write-Host ""
Write-Host "Done. Run the checks with:"
Write-Host "  .\.venv\Scripts\python.exe economics_check.py"
Write-Host "  .\.venv\Scripts\python.exe economics_sim.py --out economics_check_out"
