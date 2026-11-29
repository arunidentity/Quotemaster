param([Parameter(Mandatory=$true)][string]$Source, [Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$word.AutomationSecurity = 3
$discard = 0
try {
    $document = $word.Documents.Open($Source, $false, $true, $false)
    try {
        $document.SaveAs2($Destination, 12)
    } finally {
        $document.Close([ref]$discard)
    }
} finally {
    $word.Quit([ref]$discard)
}
