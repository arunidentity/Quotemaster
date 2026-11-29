param([Parameter(Mandatory=$true)][string]$Docx)
$ErrorActionPreference = 'Stop'
$source = (Get-Item -LiteralPath $Docx).FullName
$pdf = [IO.Path]::ChangeExtension($source, '.pdf')
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$word.AutomationSecurity = 3
$discard = 0
try {
    $document = $word.Documents.Open($source, $false, $true, $false)
    try {
        $document.Repaginate()
        $document.ExportAsFixedFormat($pdf, 17)
    } finally {
        $document.Close([ref]$discard)
    }
} finally {
    $word.Quit([ref]$discard)
}

