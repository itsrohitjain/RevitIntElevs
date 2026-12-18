# Renders "IE" icon options to docs\icon_options.png for review.
#   A: plain IE   B: IE in an outlined rounded square   C: IE knocked out of a solid tile
# Run: powershell -ExecutionPolicy Bypass -File tools\make_icons.ps1
param([string]$OutDir = "$PSScriptRoot\..\docs")
Add-Type -AssemblyName System.Drawing
New-Item -ItemType Directory -Force $OutDir | Out-Null

function RoundRect([single]$x, [single]$y, [single]$w, [single]$h, [single]$r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = 2 * $r
    $p.AddArc($x, $y, $d, $d, 180, 90); $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90); $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90)
    $p.CloseFigure(); return $p
}

function IE-Icon([int]$S, [string]$style, $ink, $paper) {
    $bmp = New-Object System.Drawing.Bitmap $S, $S
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'AntiAliasGridFit'
    $g.Clear([System.Drawing.Color]::Transparent)
    $k = $S / 96.0
    $textColor = $ink
    $box = 0.86
    if ($style -eq 'B') {
        $pen = New-Object System.Drawing.Pen $ink, ([single](6 * $k))
        $g.DrawPath($pen, (RoundRect (5 * $k) (5 * $k) (86 * $k) (86 * $k) (14 * $k)))
        $box = 0.52
    } elseif ($style -eq 'C') {
        $g.FillPath((New-Object System.Drawing.SolidBrush $ink), (RoundRect (3 * $k) (3 * $k) (90 * $k) (90 * $k) (16 * $k)))
        $textColor = $paper
        $box = 0.56
    }
    # exact centring: turn the letters into a path, measure the ink bounds,
    # scale to the target width and move the bounds' centre to the icon centre
    $fam = New-Object System.Drawing.FontFamily 'Segoe UI Black'
    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddString('IE', $fam, [int][System.Drawing.FontStyle]::Bold, [single]100, (New-Object System.Drawing.PointF 0, 0), [System.Drawing.StringFormat]::GenericTypographic)
    $bd = $path.GetBounds()
    $scale = ($S * $box) / $bd.Width
    $m = New-Object System.Drawing.Drawing2D.Matrix
    $m.Translate([single]($S / 2.0), [single]($S / 2.0))
    $m.Scale([single]$scale, [single]$scale)
    $m.Translate([single](-($bd.X + $bd.Width / 2.0)), [single](-($bd.Y + $bd.Height / 2.0)))
    $path.Transform($m)
    $g.FillPath((New-Object System.Drawing.SolidBrush $textColor), $path)
    $g.Dispose(); return $bmp
}

$ink = [System.Drawing.ColorTranslator]::FromHtml('#2B2F36')
$inkDark = [System.Drawing.ColorTranslator]::FromHtml('#E8EAED')
$white = [System.Drawing.Color]::White
$darkBg = [System.Drawing.ColorTranslator]::FromHtml('#3B3F46')
$names = @('A  plain', 'B  outlined', 'C  solid tile')
$sheet = New-Object System.Drawing.Bitmap 900, 380
$g = [System.Drawing.Graphics]::FromImage($sheet)
$g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'AntiAlias'; $g.InterpolationMode = 'HighQualityBicubic'
$g.Clear($white)
$g.FillRectangle((New-Object System.Drawing.SolidBrush $darkBg), 0, 290, 900, 90)
$hdr = New-Object System.Drawing.Font 'Segoe UI', 15, ([System.Drawing.FontStyle]::Bold)
$small = New-Object System.Drawing.Font 'Segoe UI', 10
$tb = New-Object System.Drawing.SolidBrush $ink
$styles = @('A', 'B', 'C')
for ($i = 0; $i -lt 3; $i++) {
    $x = 30 + 300 * $i
    $big = IE-Icon 384 $styles[$i] $ink $white
    $dk = IE-Icon 384 $styles[$i] $inkDark $darkBg
    $g.DrawString($names[$i], $hdr, $tb, $x, 10)
    $g.DrawImage($big, $x, 50, 200, 200)
    $g.DrawString('ribbon:', $small, $tb, $x + 210, 130)
    $g.DrawImage($big, $x + 215, 155, 32, 32)
    $g.DrawImage($dk, $x + 60, 304, 64, 64)
    $g.DrawImage($dk, $x + 140, 320, 32, 32)
}
$g.DrawString('dark ribbon', $small, (New-Object System.Drawing.SolidBrush $inkDark), 8, 292)
$g.Dispose()
$out = Join-Path $OutDir 'icon_options.png'
$sheet.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Output "wrote $out"

# ---- export the chosen style (B, outlined) as the button icons
$btn = "$PSScriptRoot\..\src\IntElevs.extension\Int Elevs.tab\Room Tools.panel\Int Elevs.pushbutton"
foreach ($pair in @(@('icon.png', $ink, $white), @('icon.dark.png', $inkDark, $darkBg))) {
    $big = IE-Icon 384 'B' $pair[1] $pair[2]
    $dst = New-Object System.Drawing.Bitmap 96, 96
    $gg = [System.Drawing.Graphics]::FromImage($dst)
    $gg.InterpolationMode = 'HighQualityBicubic'; $gg.PixelOffsetMode = 'HighQuality'
    $gg.Clear([System.Drawing.Color]::Transparent)
    $gg.DrawImage($big, 0, 0, 96, 96); $gg.Dispose()
    $dst.Save((Join-Path $btn $pair[0]), [System.Drawing.Imaging.ImageFormat]::Png)
    Write-Output "wrote $(Join-Path $btn $pair[0])"
}
