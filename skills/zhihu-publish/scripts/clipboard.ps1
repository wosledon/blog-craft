param(
    [Parameter(Mandatory = $true)]
    [string]$Path
)

$text = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
Set-Clipboard -Value $text
Write-Output ("Copied {0} characters from {1}" -f $text.Length, $Path)
