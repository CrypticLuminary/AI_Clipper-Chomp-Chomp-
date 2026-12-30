param([Parameter(Mandatory=$true)][string]$Manifest,[Parameter(Mandatory=$true)][string]$OutFile,[Parameter(Mandatory=$true)][string]$ExpectedManifestHash,[Parameter(Mandatory=$true)][string]$IndependentLabelFile,[Parameter(Mandatory=$true)][string]$IndependentLabelHash)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $OutFile){throw 'Do not rerun OCR'}
if((Get-FileHash -LiteralPath $Manifest -Algorithm SHA256).Hash -ne $ExpectedManifestHash){throw 'manifest changed'}
if((Get-FileHash -LiteralPath $IndependentLabelFile -Algorithm SHA256).Hash -ne $IndependentLabelHash){throw 'independent labels not frozen'}
$m=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json
if((Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash -ne $m.ocr_script_sha256){throw 'OCR script changed'}
Add-Type -AssemblyName System.Runtime.WindowsRuntime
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
$available=@([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages|ForEach-Object {$_.LanguageTag})
$maxdim=[Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$records=@();$status='not_started';$sw=[Diagnostics.Stopwatch]::StartNew()
try {
    foreach($f in $m.frames){
        if((Get-FileHash -LiteralPath $f.image_file -Algorithm SHA256).Hash -ne $f.png_sha256){throw 'image bytes changed'}
        $w=[int]$f.native_shape[1];$h=[int]$f.native_shape[0]
        if($w -gt $maxdim -or $h -gt $maxdim){throw 'image exceeds engine dimensions'}
        $t=[Diagnostics.Stopwatch]::StartNew()
        $file=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($f.image_file)) ([Windows.Storage.StorageFile])
        $stream=Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        try {
            $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            if($decoder.PixelWidth -ne $w -or $decoder.PixelHeight -ne $h){throw 'decoded image dimensions changed'}
            $bitmap=Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
            try {
                $result=Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
                $elapsed=$t.Elapsed.TotalSeconds
                $lines=@(foreach($line in $result.Lines){
                    $words=@(foreach($word in $line.Words){$r=$word.BoundingRect;[ordered]@{text=$word.Text;rect=@([double]$r.X,[double]$r.Y,[double]$r.Width,[double]$r.Height)}})
                    [ordered]@{text=$line.Text;words=$words}
                })
                $records+= [ordered]@{id=$f.id;case=$f.case;r12_ms=$f.r12_ms;original_ms=$f.original_ms;source_pts=$f.source_pts;png_sha256=$f.png_sha256;recognizer_language=$language;decoded_dimensions=@($w,$h);text=$result.Text;lines=$lines;text_angle=$result.TextAngle;elapsed_seconds=$elapsed}
            } finally {$bitmap.Dispose()}
        } finally {$stream.Dispose()}
    }
    $status='complete'
} catch {$status='failed_stop';$failure=$_.Exception.Message;Write-Warning $failure}
finally {
    $o=[ordered]@{status=$status;failure=$failure;manifest_sha256=$ExpectedManifestHash.ToLower();independent_label_sha256=$IndependentLabelHash.ToLower();engine='Windows.Media.Ocr.OcrEngine.RecognizeAsync';language=$language;available_languages=$available;max_dimension=$maxdim;powershell=$PSVersionTable.PSVersion.ToString();os=[Environment]::OSVersion.VersionString;frame_calls=$records.Count;total_seconds=$sw.Elapsed.TotalSeconds;records=$records}
    $o|ConvertTo-Json -Depth 20|Set-Content -LiteralPath $OutFile -Encoding UTF8
}
if($status -ne 'complete'){exit 1}
Write-Output ('OCR complete frames='+$records.Count+' seconds='+$sw.Elapsed.TotalSeconds)

