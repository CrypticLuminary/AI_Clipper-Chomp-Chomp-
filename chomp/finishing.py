"""Small original synth bank. Cues are placed only on a cited story beat."""
from array import array
from math import pi, sin, exp
import wave

from .artifacts import digest_file, staged_file
from .sound import SoundCue

# size, ASS BGR, outline
STYLES = {"classic":(11,"FFFFFF",1.6), "minimal":(10,"FFFFFF",1),
          "arcade":(13,"4EFFCE",2), "reaction":(14,"28E6FF",2.2),
          "ice":(12,"FFFF71",1.8), "neon":(12,"E380FF",2),
          "sport":(13,"55FF85",2), "amber":(12,"62AEFF",1.8),
          "paper":(11,"D6F3FF",1.3), "bold":(14,"FFFFFF",2.3)}
TONES = {"surprise":(430,920), "success":(523,659,784), "fail":(311,233,165),
         "suspense":(155,164,155), "reveal":(330,494,740), "awkward":(400,377),
         "impact":(115,72), "playful":(440,660,554,880), "question":(370,466),
         "sparkle":(988,1318,1760)}
VARIANTS = 20


def caption_style(style, name):
    if name=="classic":
        return style
    size,color,outline = STYLES[name]
    fields = [part for part in style.split(",") if not part.startswith(("FontSize=","Outline="))]
    return ",".join(fields+[f"FontSize={size}",f"PrimaryColour=&H00{color}",f"Outline={outline}"])


def synth(path, mood, variant):
    notes = TONES[mood]
    rate = 24000
    n = int(rate*(.075+.014*(variant//5)))
    data = array("h")
    for base in notes:
        freq = base*2**((variant%5-2)/12)
        for i in range(n):
            t = i/rate
            phase = 2*pi*freq*t
            env = min(1,i/90,(n-i)/220)*exp(-2.9*i/n)
            data.append(int(21500*env*(sin(phase)+.18*sin(2*phase))))
    with staged_file(path) as temp:
        with wave.open(str(temp),"wb") as wav:
            wav.setparams((1,2,rate,0,"NONE","NONE"))
            wav.writeframes(data.tobytes())
        temp.replace(path)
    return len(data)*1000//rate


def effects(root, record, req, start, end):
    if not req or req.cue=="off":
        return ()
    boundary = record["boundary"]
    mood = boundary.get("mood") if req.cue=="auto" else req.cue
    if mood not in TONES:
        return ()
    marks = boundary.get("citations", ())
    at = marks[2][1] if len(marks)==4 else record["candidate"]["anchor_ms"]
    if not start <= at < end-100:
        return ()
    variant = (at//10)%VARIANTS
    path = (root/"effects"/f"{mood}-{variant}.wav").resolve()
    path.parent.mkdir(exist_ok=True,parents=True)
    duration = synth(path,mood,variant)
    return (SoundCue(str(path),at,min(duration,end-at),0,-16.,digest_file(path)),)



def portrait_ass(srt, width, height, theme, placement, *, opening=None):
    """Author in output pixels so SRT default margins cannot shrink the usable area."""
    from .captions import _width
    import re

    def timestamp(value):
        h,m,s,ms = map(int,re.split(r"[:,]",value))
        return f"{h}:{m:02}:{s:02}.{ms//10:02}"

    size, color, _ = STYLES[theme]
    desired = round(width*min(.076,.066 + (size-10)*.0025))
    outline = max(1.4,round(width*.0038,1))
    shadow = max(1,round(width*.002))
    weight = 600 if theme == "paper" else 700
    x = round(width*.46)
    # Reserve the lower 35% for app controls, accounting for two lines,
    # descenders, outline and shadow even when choosing the largest preset.
    y = round(height*{"lower":.611,"middle":.485,"upper":.265}[placement])
    if placement == "lower":
        y = min(y, round(.65*height - desired - outline - shadow))
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "ScaledBorderAndShadow: yes","WrapStyle: 2","[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Speech,Segoe UI,{desired},&H00{color},&H00{color},&H20100C08,&H65060402,"
        f"0,0,0,0,100,100,0,0,1,{outline},{shadow},5,0,0,0,1",
        "[Events]","Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
    ]
    for i,block in enumerate(re.split(r"\n\s*\n",srt.strip())):
        _,timing,*words = block.splitlines()
        start,end = map(timestamp,timing.split(" --> "))
        # A verbatim opening hook already displays the full first cue. The
        # 1.75 s title fades out over its final 120 ms. Keep the SRT intact.
        if (i == 0 and opening and start == "0:00:00.00" and end <= "0:00:01.63"
                and " ".join(opening.split()) == " ".join(" ".join(words).split())):
            continue
        clean = [line.translate(str.maketrans({"{":"(","}":")","\\":"／"})) for line in words]
        # Add headroom for unusually wide caps even when the character count fits.
        longest = max((_width(t) + sum(.6 if c in "MW" else .22 if c.isupper() else 0
                                       for c in t) for t in clean),default=1)
        font = min(desired,round(width*1.38/max(1,longest)))
        text = r"\N".join(clean)
        lines.append(f"Dialogue: 0,{start},{end},Speech,,0,0,0,,"
                     f"{{\\pos({x},{y})\\b{weight}\\fs{max(font,1)}}}{text}")
    return "\n".join(lines)+"\n"
