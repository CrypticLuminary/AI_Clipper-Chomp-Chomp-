"""Bounded, opt-in OCR witness acquisition. Literal text is not an event or payment claim."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .artifacts import artifact_key, digest_file
from .evidence_clock import native_sample
from .evidence_index import EvidenceObservation

MAX_REGIONS = 4
MAX_PIXELS = 8_500_000
MAX_IMAGE_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True)
class VisualFrame:
    source_id: str
    stream_index: int
    origin_us: int
    pts: int
    time_base: Fraction
    image_path: Path
    image_sha256: str
    width: int
    height: int

    def __post_init__(self):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", self.source_id) or not re.fullmatch(r"[0-9a-f]{64}", self.image_sha256):
            raise ValueError("invalid source/image identity")
        if any(type(x) is not int for x in (self.stream_index, self.origin_us, self.pts, self.width, self.height)) or self.stream_index < 0 or min(self.width, self.height) <= 0 or not isinstance(self.time_base, Fraction) or self.time_base <= 0:
            raise ValueError("invalid frame geometry or clock")
        if self.width*self.height > MAX_PIXELS:
            raise ValueError("source image exceeds pixel budget")

    def binding(self):
        return native_sample(self.source_id, self.stream_index, self.origin_us, self.pts, self.time_base, [])

    def verify(self):
        path = Path(self.image_path).resolve(strict=True)
        if not path.is_file() or path.stat().st_size > MAX_IMAGE_BYTES or digest_file(path) != self.image_sha256:
            raise ValueError("image identity or size mismatch")
        return path


@dataclass(frozen=True)
class Region:
    x: int
    y: int
    width: int
    height: int
    scale: int = 2

    def validate(self, frame):
        if any(type(x) is not int for x in (self.x,self.y,self.width,self.height,self.scale)):
            raise ValueError("integral ROI required")
        if min(self.x,self.y) < 0 or min(self.width,self.height) <= 0 or self.scale not in (1,2) or self.x+self.width > frame.width or self.y+self.height > frame.height or self.width*self.height*self.scale**2 > MAX_PIXELS:
            raise ValueError("invalid or excessive ROI")

    def as_dict(self):
        return {"native_xywh":[self.x,self.y,self.width,self.height], "scale":self.scale,
                "processed_size":[self.width*self.scale,self.height*self.scale]}


# Existing R39/R40 WinRT bridge mechanics; no external service/provider or GPU.
# JSON is sent through stdin; filenames/content never become executable script.
_PS = r"""
$ErrorActionPreference='Stop'
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$j=[Console]::In.ReadToEnd()|ConvertFrom-Json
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
if(!$asTask){throw 'WinRT async bridge unavailable'}
function Await($Op,[Type]$ResultType){$t=$asTask.MakeGenericMethod($ResultType).Invoke($null,@($Op)); $t.GetAwaiter().GetResult()}
$lang=[Windows.Globalization.Language]::new($j.language)
if(![Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)){throw 'OCR language unavailable'}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if(!$engine){throw 'OCR engine unavailable'}
if($engine.RecognizerLanguage.LanguageTag -ne $j.language){throw 'wrong OCR language'}
function File-Sha256([string]$p){$h=[Security.Cryptography.SHA256]::Create(); $f=[IO.File]::OpenRead($p); try {[BitConverter]::ToString($h.ComputeHash($f)).Replace('-','').ToLowerInvariant()} finally {$f.Dispose();$h.Dispose()}}
if((File-Sha256 $j.path) -ne $j.sha256){throw 'source image changed'}
$src=[System.Drawing.Bitmap]::new($j.path)
try {
    if($src.Width -ne $j.native_size[0] -or $src.Height -ne $j.native_size[1]){throw 'source dimensions differ'}
    $rows=@()
    foreach($r in $j.regions){
        $x=[int]$r.native_xywh[0];$y=[int]$r.native_xywh[1];$tw=[int]$r.native_xywh[2];$th=[int]$r.native_xywh[3]
        $w=[int]$r.processed_size[0];$h=[int]$r.processed_size[1]
        $maxdim=[Windows.Media.Ocr.OcrEngine]::MaxImageDimension
        if($w -gt $maxdim -or $h -gt $maxdim){throw 'OCR dimensions exceed engine maximum'}
        $t=[Diagnostics.Stopwatch]::StartNew()
        $filePath=$j.path
        if($x -ne 0 -or $y -ne 0 -or $tw -ne $src.Width -or $th -ne $src.Height -or $r.scale -ne 1){
            $filePath=$j.temp
            $bmp=[System.Drawing.Bitmap]::new($w,$h,[System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
            try {
                $g=[System.Drawing.Graphics]::FromImage($bmp)
                try {
                    $g.InterpolationMode=[System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
                    $g.PixelOffsetMode=[System.Drawing.Drawing2D.PixelOffsetMode]::Half
                    $g.CompositingMode=[System.Drawing.Drawing2D.CompositingMode]::SourceCopy
                    $g.DrawImage($src,[System.Drawing.Rectangle]::new(0,0,$w,$h),$x,$y,$tw,$th,[System.Drawing.GraphicsUnit]::Pixel)
                } finally {$g.Dispose()}
                $bmp.Save($filePath,[System.Drawing.Imaging.ImageFormat]::Png)
            } finally {$bmp.Dispose()}
        }
        $hash=(File-Sha256 $filePath)
        $f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($filePath)) ([Windows.Storage.StorageFile])
        $s=Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        try {
            $d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
            if($d.PixelWidth -ne $w -or $d.PixelHeight -ne $h){throw 'processed dimensions differ'}
            $b=Await ($d.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
            try {
                $res=Await ($engine.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult])
                $lines=@(foreach($l in $res.Lines){[ordered]@{text=$l.Text;words=@(foreach($word in $l.Words){$rect=$word.BoundingRect;[ordered]@{text=$word.Text;rect=@([double]$rect.X,[double]$rect.Y,[double]$rect.Width,[double]$rect.Height)}})}})
                $rows+= [ordered]@{text=$res.Text;lines=$lines;angle=$res.TextAngle;image_sha256=$hash;dimensions=@($w,$h);elapsed_seconds=$t.Elapsed.TotalSeconds;language=$engine.RecognizerLanguage.LanguageTag}
            } finally {$b.Dispose()}
        } finally {$s.Dispose()}
        if($filePath -eq $j.temp){[IO.File]::Delete($j.temp)}
    }
    ConvertTo-Json -InputObject @($rows) -Depth 20 -Compress
} finally {$src.Dispose()}
"""


def winrt_ocr(frame, regions, *, language="en-GB", timeout=30):
    """Return actual local WinRT raw reads, one per region; unavailable raises."""
    if os.name != "nt":
        raise RuntimeError("WinRT OCR requires Windows")
    if not re.fullmatch(r"[A-Za-z0-9-]{2,35}", language):
        raise ValueError("invalid OCR language")
    if type(timeout) not in (int,float) or not 0 < timeout <= 60:
        raise ValueError("invalid timeout")
    path = frame.verify()
    regions = tuple(regions)
    if not 1 <= len(regions) <= MAX_REGIONS or len(set(regions)) != len(regions):
        raise ValueError("invalid region count")
    for r in regions:
        r.validate(frame)
    with tempfile.TemporaryDirectory(prefix="chomp-ocr-") as td:
        payload = {"path":str(path),"sha256":frame.image_sha256,"language":language,
                   "native_size":[frame.width,frame.height],
                   "regions":[r.as_dict() for r in regions],"temp":str(Path(td)/"roi.png")}
        exe = Path(os.environ["SystemRoot"])/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        encoded = base64.b64encode(_PS.encode("utf-16le")).decode("ascii")
        proc = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                              input=json.dumps(payload), encoding="utf-8", capture_output=True,
                              timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        if proc.returncode:
            raise RuntimeError("WinRT OCR failed")
        rows = json.loads(proc.stdout)
        if not isinstance(rows,list) or len(rows)!=len(regions):
            raise RuntimeError("incomplete WinRT OCR result")
        frame.verify()
        return rows


def _native_polygon(rect, angle, region):
    """WinRT rect is in deskewed coordinates; unknown orientation stays unknown."""
    if not isinstance(rect,(list,tuple)) or len(rect)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) for x in rect):
        raise ValueError("invalid word geometry")
    x,y,w,h = rect
    if w<=0 or h<=0:
        raise ValueError("invalid word bounds")
    if angle is None:
        return None
    if type(angle) not in (int,float) or not math.isfinite(angle):
        raise ValueError("invalid text orientation")
    # Explicitly preserve the raw rectangle for rotated text. The deskewed
    # canvas geometry has not been validated for this decoder; fail closed.
    if angle != 0:
        return None
    pw,ph = region.width*region.scale,region.height*region.scale
    if x<0 or y<0 or x+w>pw or y+h>ph:
        raise ValueError("word outside processed image")
    return [[region.x+px/region.scale,region.y+py/region.scale]
            for px,py in ((x,y),(x+w,y),(x+w,y+h),(x,y+h))]


def literal_observation(frame, region, raw):
    """Map one actual read to an immutable source-scoped point witness."""
    region.validate(frame)
    if raw.get("dimensions") != region.as_dict()["processed_size"] or not re.fullmatch(r"[0-9a-f]{64}",raw.get("image_sha256","")):
        raise ValueError("invalid OCR delivery receipt")
    if region == Region(0,0,frame.width,frame.height,1) and raw["image_sha256"] != frame.image_sha256:
        raise ValueError("whole-frame input hash mismatch")
    if not isinstance(raw.get("text"),str) or not isinstance(raw.get("lines"),list) or not isinstance(raw.get("language"),str):
        raise ValueError("invalid OCR raw result")
    angle = raw.get("angle")
    if angle is not None and (type(angle) not in (int,float) or not math.isfinite(angle)):
        raise ValueError("invalid text orientation")
    elapsed = raw.get("elapsed_seconds")
    if type(elapsed) not in (int,float) or not math.isfinite(elapsed) or elapsed<0:
        raise ValueError("invalid OCR cost")
    lines=[]
    for line in raw["lines"]:
        if not isinstance(line.get("text"),str) or not isinstance(line.get("words"),list):
            raise ValueError("invalid OCR line")
        words=[]
        for word in line["words"]:
            if not isinstance(word.get("text"),str):
                raise ValueError("invalid OCR word")
            poly=_native_polygon(word.get("rect"),angle,region)
            words.append({"text":word["text"],"processed_rect":word["rect"],"native_polygon":poly,"confidence":None})
        lines.append({"text":line["text"],"words":words})
    binding=frame.binding()
    detail={"schema":"chomp-literal-ocr/1","source_id":frame.source_id,"stream_index":frame.stream_index,
            "origin_us":frame.origin_us,"frame":binding,"source_image_sha256":frame.image_sha256,
            "native_size":[frame.width,frame.height],"transform":region.as_dict(),
            "source_relation":"caller_bound_image_verified_by_sha256",
            "processed_image_sha256":raw["image_sha256"],"engine":"Windows.Media.Ocr.OcrEngine",
            "language":raw["language"],"text":raw["text"],"lines":lines,"text_angle":angle,
            "confidence":None,"geometry_state":"native_mapped" if angle==0 else "unverified_orientation",
            "reading_state":"literal_unverified" if raw["text"].strip() else "no_text_detected_unknown",
            "track_id":None,"event_instance_count":None,"semantic_outcome":"unknown"}
    point=Fraction(*binding["canonical_ms"])
    key=artifact_key(["literal_ocr/1",frame.source_id,binding["observation_id"],detail])
    return EvidenceObservation(key,"visual","literal_text",point,point,
                               json.dumps(detail,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")))


def acquire_literal(frame, *, unresolved_regions=(), backend=winrt_ocr):
    """Whole frame plus explicitly requested narrow refinements; never auto-tile.

    Caller must supply candidate-local unresolved region(s); no semantic acceptance,
    temporal tracking, claim inference, or automatic backend invocation.
    """
    frame.verify()
    whole=Region(0,0,frame.width,frame.height,1)
    regions=(whole,*tuple(unresolved_regions))
    if len(regions)>MAX_REGIONS or len(set(regions))!=len(regions):
        raise ValueError("duplicate or excessive OCR regions")
    for region in regions:
        region.validate(frame)
    raw=backend(frame,regions)
    if len(raw)!=len(regions):
        raise ValueError("missing OCR results")
    observations=tuple(literal_observation(frame,r,v) for r,v in zip(regions,raw))
    return {"observations":observations,"actual_calls":len(raw),
            "elapsed_seconds":sum(v["elapsed_seconds"] for v in raw),
            "instance_count":None,"coverage":"only_requested_regions"}



