[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root "skills"
$dest = Join-Path $root ".agents\skills"

if (-not (Test-Path -LiteralPath $source)) {
    throw "skills directory not found: $source"
}

New-Item -ItemType Directory -Force -Path $dest | Out-Null

Get-ChildItem -LiteralPath $source -Directory | ForEach-Object {
    $name = $_.Name
    $target = Join-Path $dest $name

    if (Test-Path -LiteralPath $target) {
        $item = Get-Item -LiteralPath $target -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            Remove-Item -LiteralPath $target -Force
        } else {
            Write-Warning "Skipping non-link path: $target"
            return
        }
    }

    cmd /c mklink /J "$target" "$($_.FullName)" | Out-Null
    Write-Host "Linked $name -> $($_.FullName)"
}
