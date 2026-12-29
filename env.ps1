# Run in every new PowerShell window:  . .\env.ps1
$root = $PSScriptRoot
$env:UV_CACHE_DIR = "$root\tools\uv-cache"
$env:UV_PYTHON_INSTALL_DIR = "$root\tools\python"
$env:UV_PYTHON_BIN_DIR = "$root\tools\bin"
$env:UV_PYTHON_PREFERENCE = "only-managed"
$env:UV_PYTHON_INSTALL_REGISTRY = "0"
$env:PYINSTALLER_CONFIG_DIR = "$root\tools\pyinstaller"
$env:TEMP = "$root\tmp"
$env:TMP = "$root\tmp"
$env:PATH = "$root\tools\uv;$env:PATH"
