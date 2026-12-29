"""Match printed lower thirds to the supplied campaign directory, never by face."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

# A fixed script reads only the extracted PNGs in a private temporary directory.
# No user-supplied strings are interpolated into PowerShell source.
_OCR = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1
} | Select-Object -First 1
function Get-WinResult($op, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null,@($op))
    return $task.GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
foreach ($item in Get-ChildItem -File -Filter *.png | Sort-Object Name) {
    $file = Get-WinResult ([Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]::GetFileFromPathAsync($item.FullName)) ([Windows.Storage.StorageFile])
    $stream = Get-WinResult ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime])
    $decoder = Get-WinResult ([Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Get-WinResult ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime])
    $result = Get-WinResult ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime])
    Write-Output ($item.BaseName + ' ' + $result.Text)
    $bmp.Dispose()
    $stream.Dispose()
}
"""


def read_labels(source, times, *, full_frame=False, high_contrast=False):
    if os.name != "nt":
        return {}
    video_filter = "scale=1000:-2" if full_frame else "crop=iw:ih*0.42:0:ih*0.58,scale=1500:-2"
    if high_contrast:
        # Isolate bright lower-third lettering from the scene behind it.
        video_filter = "crop=iw:ih*0.42:0:ih*0.58,scale=1920:-2,format=gray,lut=y='if(gt(val,214),0,255)'"
    with tempfile.TemporaryDirectory(prefix="chomp-labels-") as folder:
        for at in times:
            subprocess.run(["ffmpeg","-loglevel","error","-nostdin","-ss",str(at/1000),
                            "-i",str(Path(source).resolve()),"-frames:v","1",
                            "-vf",video_filter,
                            str(Path(folder)/f"{at}.png")], check=True,timeout=12,
                           capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",_OCR],
                                cwd=folder,check=True,timeout=18,capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        return {int(line.split()[0]):line.partition(" ")[2]
                for line in result.stdout.decode("utf-8","replace").splitlines()
                if line.split() and line.split()[0].isdigit()}


ENTRY = re.compile(r"""([\w][\w '’".-]{0,48}?)\s+[-–—]\s+(@[\w.]{2,36})""")


def _has_name(name, text):
    return re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", text.casefold())


def match_labels(directory, labels, *additional_scans):
    def normalized(text):
        return re.sub(r"[\W_]", "", text.casefold())
    hits = []
    for entry in directory:
        m = ENTRY.fullmatch(entry)
        if not m:
            continue
        name, handle = m.groups()
        # Require both fields in the same reading. Two scans of one frame
        # are still only one piece of evidence.
        times = sorted({at for scan in (labels, *additional_scans)
                        for at, text in scan.items() if _has_name(name, text)
                        and any(normalized(word) == normalized(handle) for word in text.split())})
        if times:
            hits.append(dict(name=name,handle=handle,frames_ms=times))
    return hits[0] if len(hits)==1 and len(hits[0]["frames_ms"])>=2 else None


def identify_card(directory, source, start, end):
    times = [start+d for d in (850,1700,2550,3200,4750) if start+d < end]
    try:
        labels = read_labels(source, times)
        card = match_labels(directory, labels)
        if card:
            return card
        # A card can disappear before the next regular sample. Retry around
        # the first visible roster name without guessing from the name alone.
        names = [m.group(1) for entry in directory if (m := ENTRY.fullmatch(entry))]
        for at in times:
            if any(_has_name(name, labels.get(at, "")) for name in names):
                nearby = [t for t in (at - 450, at, at + 450) if start <= t < end]
                retry = read_labels(source, nearby, high_contrast=True)
                return match_labels(directory, labels, retry)
        return None
    except (OSError,subprocess.SubprocessError):
        return None


def _sentences(segment):
    """Yield sentence-aligned quotes with the confidence of just their own words."""
    # ASR segments can cover several sentences or stop mid-sentence. The word
    # validation contract guarantees identical text after whitespace removal.
    word_spans = []
    offset = 0
    for word in segment.words:
        stop = offset + len("".join(word.text.split()))
        word_spans.append((offset, stop, word.confidence))
        offset = stop
    offset = 0
    for text in re.split(r"(?<=[.?!])\s+", " ".join(segment.text.split())):
        left = offset
        offset += len(text.replace(" ", ""))
        if not text.endswith((".", "!", "?")) or text.endswith("..."):
            continue
        if any(conf is not None and conf < .45 for a,b,conf in word_spans if a < offset and b > left):
            continue
        yield text


def campaign_title(segments, start, end, card, suggestion):
    """Rank complete verbatim sentences. A printed name is a topic, not speaker attribution."""
    from .editorial import validate_title
    prefix = card["name"]+" — " if card else ""
    choices = []
    preferred = (suggestion or "").casefold().rstrip(".!?")
    for s in segments:
        if not start <= s.start_ms < s.end_ms <= end:
            continue
        for phrase in _sentences(s):
            if re.search(r"\b(?:(?:mother)?fuck\w*|shit\w*|bitch\w*|ass)\b", phrase, re.I):
                continue
            words = re.findall(r"[\w’']+", phrase.casefold())
            if len(set(words)) < 3 or not phrase[0].isupper():
                continue
            if re.fullmatch(r"(?:(?:hey|so|like|and) )?you know what i(?:['’]m saying| mean)",
                            " ".join(words)):
                continue
            try:
                value = validate_title(prefix+phrase)
            except ValueError:
                continue
            score = (phrase.endswith("?")*2 + (phrase.casefold().rstrip(".!?")==preferred)*2
                     + min(6,len(set(words))))
            choices.append((score,-s.start_ms,value))
    return max(choices)[-1] if choices else None
