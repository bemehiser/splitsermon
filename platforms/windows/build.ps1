# Build the Windows installer. Run it in PowerShell on Windows:
#
#     platforms\windows\build.ps1
#
# Needs uv and Inno Setup 6 (https://jrsoftware.org/isinfo.php; the command iscc must be on the PATH).
# The result is dist\SplitSermon-<version>-windows-setup.exe. It is not code signed yet, so Windows
# SmartScreen shows a warning. Signing belongs in the release workflow.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

uv run --extra build pyinstaller --noconfirm platforms/splitsermon.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$version = (uv run python -c "import splitsermon; print(splitsermon.__version__)").Trim()
iscc "/DAppVersion=$version" platforms\windows\splitsermon.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
