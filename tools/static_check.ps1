# Static checks that need no Revit:
#  1. compile every .py with pyRevit's own IronPython engine (syntax only)
#  2. parse ui.xaml with WPF's XamlReader (event-handler attributes stripped,
#     since they are bound by pyRevit at runtime)
# Run: powershell -ExecutionPolicy Bypass -File tools\static_check.ps1
$ErrorActionPreference = 'Stop'
$root = Resolve-Path "$PSScriptRoot\..\src\IntElevs.extension"
$ipyDir = 'C:\Program Files\pyRevit-Master\bin\netfx\engines\IPY342'
$fail = 0

# IronPython needs System.Memory & co.; resolve them from Revit 2024's folder (same as at runtime)
$depDirs = @('C:\Program Files\Autodesk\Revit 2024', 'C:\Program Files\pyRevit-Master\bin\netfx', $ipyDir)
[AppDomain]::CurrentDomain.add_AssemblyResolve({
    param($s, $e)
    $n = (New-Object Reflection.AssemblyName $e.Name).Name + '.dll'
    foreach ($d in $depDirs) { $f = Join-Path $d $n; if (Test-Path $f) { return [Reflection.Assembly]::LoadFrom($f) } }
    return $null
})
Get-ChildItem $ipyDir -Filter *.dll | ForEach-Object { [void][Reflection.Assembly]::LoadFrom($_.FullName) }
$engine = [IronPython.Hosting.Python]::CreateEngine()
Write-Output ("IronPython " + $engine.LanguageVersion)
Get-ChildItem -Path $root -Recurse -Filter *.py | ForEach-Object {
    try {
        $src = $engine.CreateScriptSourceFromFile($_.FullName)
        [void]$src.Compile()
        Write-Output ("  OK   " + $_.FullName.Substring($root.Path.Length))
    } catch {
        $fail++
        Write-Output ("  FAIL " + $_.FullName + " : " + $_.Exception.Message)
    }
}

Add-Type -AssemblyName PresentationFramework
Get-ChildItem -Path $root -Recurse -Filter *.xaml | ForEach-Object {
    $text = [IO.File]::ReadAllText($_.FullName)
    $stripped = [regex]::Replace($text, '\s(Click|Checked|Unchecked|SelectionChanged|TextChanged)="[^"]*"', '')
    try {
        $w = [Windows.Markup.XamlReader]::Parse($stripped)
        $names = @('SheetCombo','ScaleCombo','SectionTypeCombo','TemplateCombo','OffsetBox','FarClipBox',
                   'HeightModeCombo','TopBox','BottomBox','StartWallCombo','PocketCheck','PocketWidthBox',
                   'PocketDepthBox','TitleCheck','PatternCombo','TextTypeCombo','PositionCombo','AlignCombo',
                   'TitleGapBox','RoomGapBox','OutlineCheck','OutlineWeightBox','SrcActive','SrcLinked',
                   'RoomCount','RoomHint','StatusText','RunButton','CancelButton','SubTitle','LogPathText',
                   'TopLabel','BottomLabel','HeightHint','ModeSelected','ModePick','ViewKindCombo','ViewTypeLabel','ViewGapBox','OffsetLabel','FarClipLabel','PocketWidthLabel','PocketDepthLabel','NameSourceCombo','PrefixBox','NamePreview','ViewGapLabel','RoomGapLabel','TitleGapLabel','TitleGrid')
        $missing = @($names | Where-Object { $null -eq $w.FindName($_) })
        if ($missing.Count) { $fail++; Write-Output ("  FAIL xaml missing names: " + ($missing -join ', ')) }
        else { Write-Output ("  OK   " + $_.Name + " parsed, all " + $names.Count + " named controls found, FontFamily=" + $w.FontFamily) }
    } catch {
        $fail++
        Write-Output ("  FAIL " + $_.Name + " : " + $_.Exception.Message)
    }
}
if ($fail) { Write-Output "STATIC CHECK FAILED ($fail)"; exit 1 } else { Write-Output 'STATIC CHECK PASSED' }
