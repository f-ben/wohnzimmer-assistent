# Spracherkennung auf diesem PC starten. Beim ersten Mal wird eingerichtet und das Modell geladen.
#   powershell -ExecutionPolicy Bypass -File starten.ps1            (Parakeet)
#   powershell -ExecutionPolicy Bypass -File starten.ps1 --motor whisper
$ErrorActionPreference = "Stop"
$venv = Join-Path $PSScriptRoot ".venv"
$python = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $python)) { py -3 -m venv $venv }
# Nachinstallieren auch dann, wenn ein früherer Versuch mittendrin abgebrochen ist
& $python -c "import importlib.util as u, sys; sys.exit(0 if u.find_spec('onnx_asr') and u.find_spec('faster_whisper') else 1)"
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Installation fehlgeschlagen" }
}
& $python (Join-Path $PSScriptRoot "server.py") @args
