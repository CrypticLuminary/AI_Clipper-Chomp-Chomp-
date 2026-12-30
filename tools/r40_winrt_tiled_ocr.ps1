param([Parameter(Mandatory=$true)][string]$Manifest,[Parameter(Mandatory=$true)][string]$OutFile,[Parameter(Mandatory=$true)][string]$ExpectedManifestHash,[Parameter(Mandatory=$true)][string]$BaselineDir)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $OutFile){throw 'Do not rerun R40'}
if((Get-FileHash -LiteralPath $Manifest -Algorithm SHA256).Hash -ne $ExpectedManifestHash){throw 'manifest changed'}
$m=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json
if((Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash -ne $m.ocr_script_sha256){throw 'OCR script changed'}
foreach($p in $m.baseline_receipts.PSObject.Properties){
    if((Get-FileHash -LiteralPath (Join-Path $BaselineDir $p.Name) -Algorithm SHA256).Hash -ne $p.Value){throw 'R39 baseline receipt changed'}
}
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$null=[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$asTask=[System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'}|Select-Object -First 1
if(!$asTask){throw 'async bridge unavailable'}
function Await($Op,[Type]$ResultType){
    $t=$asTask.MakeGenericMethod($ResultType).Invoke($null,@($Op))
    $t.GetAwaiter().GetResult()
}
$lang=[Windows.Globalization.Language]::new('en-GB')
if(![Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)){throw 'local en-GB OCR unavailable'}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if(!$engine){throw 'local OCR engine creation failed'}
$language=$engine.RecognizerLanguage.LanguageTag
if($language -ne 'en-GB'){throw 'unexpected engine language'}
$maxdim=[Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$temp=Join-Path (Split-Path -Parent $OutFile) 'current-tile.png'
if(Test-Path -LiteralPath $temp){throw 'temporary tile already exists, do not overwrite'}
$records=New-Object 'System.Collections.Generic.List[object]';$status='not_started';$failure=$null;$sw=[Diagnostics.Stopwatch]::StartNew();$callCount=0
try {
    foreach($f in $m.frames){
        if((Get-FileHash -LiteralPath $f.image_file -Algorithm SHA256).Hash -ne $f.png_sha256){throw 'image bytes changed'}
        $src=[System.Drawing.Bitmap]::new($f.image_file)
        try {
            if($src.Width -ne $f.native_shape[1] -or $src.Height -ne $f.native_shape[0]){throw 'wrong image dimensions'}
            foreach($tile in $f.tiles){
                if($callCount -ge $m.max_tile_calls -or $sw.Elapsed.TotalSeconds -gt $m.max_loop_seconds){throw 'preregistered call/time cap'}
                if((Get-PSDrive -Name D).Free -lt (8GB+20MB)){throw 'D disk floor'}
                $t=[Diagnostics.Stopwatch]::StartNew()
                $x=[int]$tile.source_rect[0];$y=[int]$tile.source_rect[1];$tw=[int]$tile.source_rect[2];$th=[int]$tile.source_rect[3]
                $w=[int]$tile.scaled_dimensions[0];$h=[int]$tile.scaled_dimensions[1];$scale=[double]$tile.scale
                if($scale -ne 2 -or $w -ne $tw*2 -or $h -ne $th*2 -or $x+$tw -gt $src.Width -or $y+$th -gt $src.Height -or $w -gt $maxdim -or $h -gt $maxdim){throw 'invalid frozen tile'}
                $bmp=[System.Drawing.Bitmap]::new($w,$h,[System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
                try {
                    $g=[System.Drawing.Graphics]::FromImage($bmp)
                    try {
                        $g.InterpolationMode=[System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
                        $g.PixelOffsetMode=[System.Drawing.Drawing2D.PixelOffsetMode]::Half
                        $g.CompositingMode=[System.Drawing.Drawing2D.CompositingMode]::SourceCopy
                        $g.DrawImage($src,[System.Drawing.Rectangle]::new(0,0,$w,$h),$x,$y,$tw,$th,[System.Drawing.GraphicsUnit]::Pixel)
                    } finally {$g.Dispose()}
                    $bmp.Save($temp,[System.Drawing.Imaging.ImageFormat]::Png)
                } finally {$bmp.Dispose()}
                $tileBytes=(Get-Item -LiteralPath $temp).Length
                if($tileBytes -gt $m.one_temp_png_max_bytes){throw 'tile file cap'}
                $tileSha=(Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash.ToLower()
                $renderTime=$t.Elapsed.TotalSeconds
                $file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($temp)) ([Windows.Storage.StorageFile])
                $stream=Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
                try {
                    $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
                    if($decoder.PixelWidth -ne $w -or $decoder.PixelHeight -ne $h){throw 'decoded tile dims changed'}
                    $bitmap=Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
                    try {
                        $callCount++
                        $result=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
                        $elapsed=$t.Elapsed.TotalSeconds
                        $lines=@(foreach($line in $result.Lines){
                            $words=@(foreach($word in $line.Words){$r=$word.BoundingRect;[ordered]@{text=$word.Text;tile_rect=@([double]$r.X,[double]$r.Y,[double]$r.Width,[double]$r.Height);source_rect=@(($x+[double]$r.X/$scale),($y+[double]$r.Y/$scale),([double]$r.Width/$scale),([double]$r.Height/$scale))}})
                            [ordered]@{text=$line.Text;words=$words}
                        })
                        $records.Add([ordered]@{id=$f.id;tile_id=$tile.id;case=$f.case;r12_ms=$f.r12_ms;original_ms=$f.original_ms;source_pts=$f.source_pts;input_png_sha256=$f.png_sha256;tile_png_sha256=$tileSha;tile_bytes=$tileBytes;source_rect=$tile.source_rect;scale=$scale;decoded_dimensions=@($w,$h);recognizer_language=$language;text=$result.Text;lines=$lines;text_angle=$result.TextAngle;tile_render_seconds=$renderTime;elapsed_seconds=$elapsed})
                    } finally {$bitmap.Dispose()}
                } finally {$stream.Dispose()}
                # Only this single verified temporary output path, no recursive deletion.
                Remove-Item -LiteralPath $temp -Force
            }
        } finally {$src.Dispose()}
    }
    $status='complete'
} catch {$status='failed_stop';$failure=$_.Exception.Message;Write-Warning $failure}
finally {
    $o=[ordered]@{status=$status;failure=$failure;manifest_sha256=$ExpectedManifestHash.ToLower();engine='Windows.Media.Ocr.OcrEngine.RecognizeAsync';language=$language;max_dimension=$maxdim;gdi_interpolation='HighQualityBicubic';gdi_pixel_offset='Half';powershell=$PSVersionTable.PSVersion.ToString();os=[Environment]::OSVersion.VersionString;actual_calls=$callCount;completed_results=$records.Count;total_seconds=$sw.Elapsed.TotalSeconds;records=$records.ToArray()}
    $o|ConvertTo-Json -Depth 25|Set-Content -LiteralPath $OutFile -Encoding UTF8
}
if($status -ne 'complete'){exit 1}
Write-Output ('R40 completed calls='+$records.Count+' seconds='+$sw.Elapsed.TotalSeconds)


