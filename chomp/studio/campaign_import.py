"""Read a public campaign page and identify a small set of explicit settings."""
from html.parser import HTMLParser
from io import BytesIO
from hashlib import sha256
from urllib.parse import urlsplit
import re

from ..streambridge.network import open_media
from ..streambridge.source import resolve, BridgeError, DRIVE_HOSTS


UNSUPPORTED_DRIVE = "[unsupported-drive-link]"


def is_drive_link(link):
    try:
        return urlsplit(link).hostname in DRIVE_HOSTS | {"docs.google.com"}
    except ValueError:
        return False


def clock_ms(raw):
    parts = raw.split(":")
    return sum(round(float(v) * 1000) * 60**i for i,v in enumerate(reversed(parts)))


CLOCK = r"(?:\d{1,3}:)?\d{1,2}:[0-5]\d(?:\.\d{1,3})?"


def extract_documents(documents):
    """Read local campaign documents as one brief, preserving document boundaries."""
    if not isinstance(documents, list) or not 1 <= len(documents) <= 10:
        raise ValueError("Choose between one and ten campaign documents.")
    parts, pages = [], []
    total = 0
    for name, data in documents:
        if not isinstance(data, bytes) or not 0 < len(data) <= 10 * 1024 * 1024:
            raise ValueError("Each campaign document must be nonempty and no larger than 10 MiB.")
        total += len(data)
        if total > 10 * 1024 * 1024:
            raise ValueError("Choose up to 10 MiB of documents in total.")
        digest = sha256(data).hexdigest()
        name = name.replace("\\", "/").split("/")[-1]
        suffix = name.lower().rsplit('.', 1)[-1]
        if suffix == 'pdf':
            try:
                from pypdf import PdfReader
            except ImportError as exc:
                raise ValueError("PDF support is unavailable. Install pypdf or paste the brief text.") from exc
            try:
                pdf = PdfReader(BytesIO(data))
                if pdf.is_encrypted or len(pdf.pages) > 50:
                    raise ValueError("Use an unlocked PDF with at most 50 pages.")
                texts = []
                for page in pdf.pages:
                    # Some PDF generators position every word separately. Plain
                    # extraction then breaks even "9:16 vertical format" across lines.
                    raw = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
                    if not raw or not raw.strip():
                        raw = page.extract_text() or ""
                    lines = [" ".join(line.replace("\u200b","").split()) for line in raw.splitlines()]
                    texts.append("\n".join(line for line in lines if line))
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("Could not read the PDF. Paste the brief text instead.") from exc
        elif suffix in ('txt', 'md'):
            try:
                texts = [data.decode('utf-8-sig')]
            except UnicodeError as exc:
                raise ValueError("Save text documents as UTF-8.") from exc
        else:
            raise ValueError("Choose PDF, TXT or Markdown campaign documents.")
        if not texts or not any(t.strip() for t in texts):
            raise ValueError("A document has no readable text. Paste its text or use an OCR version.")
        for i, content in enumerate(texts, 1):
            locator = f"{name} p. {i}" if suffix == "pdf" else name
            pages.append((locator, digest, content))
            parts.append(content)
    brief = '\n\n'.join(parts)
    if len(brief) > 50000:
        raise ValueError("The combined campaign documents exceed 50,000 characters.")
    result = extract(brief, pages=pages)
    result["documents"] = [name.replace("\\","/").split("/")[-1] for name,_ in documents]
    return result


SPAN = re.compile(rf"(?<![\d:])({CLOCK})\s*(?:to|through|[-\u2013\u2014])\s*({CLOCK})(?![\d:.]\d|\d)",re.I)


class TextPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self.hidden += 1
        elif tag == "a" and not self.hidden:
            self.anchor = dict(attrs).get("href")
        elif tag in {"p", "li", "br", "div", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg"} and self.hidden:
            self.hidden -= 1
        elif tag == "a" and self.anchor and not self.hidden:
            try:
                ref = resolve(self.anchor)
                if ref.platform in {"youtube","twitch","google_drive"}:
                    self.parts.append(" "+ref.canonical_url+" ")
            except (ValueError,BridgeError):
                if is_drive_link(self.anchor):
                    # Preserve the fact of an unsupported link without leaking
                    # a resource key or other private query in an anchor.
                    self.parts.append(" "+UNSUPPORTED_DRIVE+" ")
            self.anchor = None
        elif tag in {"p", "li", "div", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def extract(brief, url=None, *, pages=()):
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 50000:
        raise ValueError("Provide a campaign brief of up to 50,000 characters.")
    found = []
    reminders = ["Check blank or unreadable page - " + loc for loc,_,txt in pages if not txt.strip()]
    from ..cast import ENTRY
    creators = [line.strip() for line in brief.splitlines() if ENTRY.fullmatch(line.strip())]
    suggestions = []
    priorities = []
    in_ctas = False
    in_sources = False
    ambiguous_social = False
    conflicts = []
    minimum, maximum = [], []
    notes = {
        "Review on-screen title requirement":r"on.?screen title|title.*on.?screen",
        "Review on-screen CTA requirement":r"\bcta\b|call.to.action",
        "Review desired moments and editing style":r"confrontation|reaction|meme.style|quotable|unexpected turns",
        "Review permitted source episode":r"current episode|new episode|older ones",
        "Confirm branding, approved assets and placement":r"logo|watermark|brand kit|overlay",
        "Verify platform, account and audience eligibility":r"tiktok|instagram|reels|youtube shorts|account|audience|followers",
        "Verify deadlines, approval and payout conditions":r"deadline|within|views|payout|pre.?approval|\$",
        "Check the permitted uses of AI":r"\bai\b|synthetic|generative",
        "Verify the creator, context, language and originality":r"creator|english|central|originality|original footage|hook|focus on",
        "Check music rights or add the required platform sound manually":r"soundtrack|music|native sound",
    }
    social_prefix = re.compile(
        r"^[ \t]*(?:(?:required|exact|mandatory) )?(?:social(?: media)?|post) captions?\b",re.I)

    def statements():
        def ordinary(loc,digest,lines):
            content = re.sub(r"(?<=\w)[ \t]*\r?\n[ \t]*(?=#[\w]+)", " ", "\n".join(lines))
            for line in re.split(r"[\r\n;]+|(?<=[.!?])\s+(?=[A-Z])",content):
                yield loc, digest, line, False
        for loc, digest, content in pages or [(None,None,brief)]:
            lines = content.splitlines()
            pending = []
            for i, raw in enumerate(lines):
                if not social_prefix.match(raw):
                    pending.append(raw)
                    continue
                yield from ordinary(loc,digest,pending)
                pending = []
                following = lines[i+1].strip() if i+1 < len(lines) else ""
                # A nonempty unlabelled next line could be continuation copy.
                # Only another recognizable campaign clause is a clear boundary.
                continuation = bool(following and not (social_prefix.match(following) or re.match(
                    r"^(?:required|mandatory|approved|allowed|permitted|source|clips?|videos?|captions?|subtitles?|include|must|no|minimum|maximum)\b",
                    following,re.I)))
                prior = next((part.strip() for part in reversed(lines[:i]) if part.strip()),"")
                platform_heading = re.fullmatch(r"(?:for )?(?:tiktok|instagram(?: reels)?|youtube(?: shorts)?|facebook)\s*:?",prior,re.I)
                continuation = continuation or bool(platform_heading)
                # Preserve literal spacing and punctuation; do not split a
                # social-copy line into unrelated campaign directives.
                yield loc, digest, raw, not continuation
            yield from ordinary(loc,digest,pending)

    last_page = None
    priority = None
    chosen_format = None
    buildup = []
    creator_first = False
    for locator, digest, line, literal_line in statements():
        raw_line = line
        if locator != last_page:
            last_page, in_ctas, in_sources = locator, False, False
        line = " ".join(line.split())
        if not line or len(line) > 500:
            continue
        lower = line.lower().replace("\u2013","-").replace("\u2014","-")
        if re.fullmatch(r"(?:allowed|approved|permitted) (?:sources?|recordings?|videos?|footage)\s*:?",lower):
            in_sources = True
            continue
        listed_source = in_sources and bool(re.fullmatch(
            r"(?:[-*] |\d+[.)] )?(?:https://[^\s<>]+|\[unsupported-drive-link\])(?: +(?:https://[^\s<>]+|\[unsupported-drive-link\]))*",line,re.I))
        if not listed_source:
            in_sources = False
        if social_prefix.match(raw_line):
            reminders.append("Review exact social caption separately from video subtitles - " + line)
            literal = re.fullmatch(r"[ \t]*(?:required|exact|mandatory) (?:social(?: media)?|post) caption:[ \t]*(\S(?:.*\S)?)[ \t]*",raw_line,re.I)
            if (literal_line and literal and not re.search(
                    r"\b(?:if|unless|or|either|depending|example|option|tiktok|instagram|youtube|facebook)\b|[{}\[\]]",
                    literal[1],re.I)):
                item = dict(field="post_caption",value=literal[1],evidence=raw_line)
                if locator:
                    item.update(locator=locator,sha256=digest)
                found.append(item)
            else:
                ambiguous_social = True
            continue
        if priority and (re.match(r"^\d+[.)]\s+",line) or
                         re.fullmatch(r"[\w &/-]{1,42} (?:style|format|clips?)",lower)):
            priority = None
        if m := re.fullmatch(r"([\w &/-]{1,50})\s*\(priority format\)",line,re.I):
            priority = m[1].strip()
            chosen_format = priority
            reminders.append("Selected priority format - "+priority)
        # Offer copy for the operator to choose. Never put URL or
        # episode-specific examples into an unrelated video automatically.
        if re.match(r"^(?:\d+[.)] )?(?:ctas?|calls? to action)\s*:?\s*$",lower):
            in_ctas = True
        elif re.match(r"^\d+[.)] ",lower):
            in_ctas = False
        if in_ctas and re.match(r"^[●•*-] (?:watch|download|follow|visit|join|subscribe)\b",lower):
            copy = line[2:].strip()
            if len(copy)<=72 and not re.search(r"https?://|\bepisode\s+\d",lower):
                suggestions.append(copy)
        for action,pattern in notes.items():
            if re.search(pattern,lower) and len(reminders)<100:
                reminders.append(action+" - "+line[:220])
        def add(field, value):
            item = {"field":field,"value":value,"evidence":line}
            if locator:
                item.update(locator=locator,sha256=digest)
            found.append(item)
        if re.search(r"\b(no ai(?![- ]generated)|ai(?: editing| use| tools)? (?:is |are )?(?:prohibited|forbidden|banned|not allowed)|do not use ai)\b",lower):
            add("ai", False)
        if re.search(r"\b(?:no|avoid) (?:added )?(?:sound effects|sfx)\b",lower):
            add("effects",False)
        if re.search(r"\b(?:original (?:audio|sound) only|no added audio)\b",lower):
            add("effects",False)
            add("audio","original")
        if re.search(r"\bno (?:burned.in )?(?:captions|subtitles)\b",lower):
            add("captions",False)
        if re.search(r"\b(?:no|avoid|without) (?:an? )?on[ -]?screen titles?\b",lower):
            add("title",False)
        if re.search(r"\b(?:no|avoid|without) (?:an? )?on[ -]?screen (?:cta|call to action)\b",lower):
            add("cta",False)
        if re.search(r"\b(?:closed|expired|paused|cancelled)\b",lower) and re.search(r"\b(?:campaign|submissions|bounty)\b",lower) and "not " not in lower:
            conflicts.append("campaign availability")
        if re.search(r"(?<![#@])\b(?:not|no|avoid|optional|example|recommend|prefer|if|unless)\b", lower):
            continue
        if re.search(r"\bon[ -]?screen titles?\b",lower) and re.search(r"\b(?:must|required|mandatory|every clip|include)\b",lower):
            add("title",True)
        if (re.search(r"\b(?:cta|call to action)\b",lower) and re.search(r"\bon[ -]?screen\b",lower)
                and re.search(r"\b(?:must|required|every clip|use|include|make sure)\b",lower)):
            add("cta",True)
        if m := re.search(r"\bhook within (?:the )?(?:first )?([1-9]) seconds?\b",lower):
            priorities.append(f"Establish the hook within {m[1]} seconds while keeping the setup and payoff.")
        if m := re.search(r"\bbuild[ -]?up (?:in|over) (\d{1,2})\s*(?:-|to)\s*(\d{1,2}) (?:secs?|seconds?)\b",lower):
            if 0 < int(m[1]) <= int(m[2]) <= 20:
                buildup.append(f"Build up the opening over {m[1]} to {m[2]} seconds.")
        if re.search(r"\bcreator(?:'s)? name (?:is |comes )?first\b",lower) and "title" in lower:
            creator_first = True
            add("creator_first",True)
        if re.match(r"^[●•*-]\s+",lower) and not re.search(r"\b(?:avoid|exclude|never|without|skip)\b",lower):
            for term in ("arguments","confrontations","strong reactions","quotable lines","personality moments",
                         "drama","tension","unexpected turns","relationships","flirting","interactions between cast",
                         "comebacks","clutch plays","funny moments","surprises","punchlines"):
                if re.search(rf"\b{term}\b",lower):
                    priorities.append(term)
        if listed_source or re.search(r"\b(?:sources?|vod|recordings?|allowed footage|use only|approved videos?|stream link)\b",lower):
            explicit = listed_source or bool(re.match(
                r"^(?:(?:allowed|approved|permitted) (?:sources?|recordings?|videos?|footage)\b|use only\b)",lower))
            # Drive files might be logos, images or reference PDFs. Only a
            # positive recording-specific clause or approved list can nominate one.
            drive_source = listed_source or bool(re.match(
                r"^(?:(?:allowed|approved|permitted) (?:sources?|recordings?|videos?|footage)\b|use only\b[^:]*\b(?:sources?|recordings?|videos?|footage)\b)",lower))
            drive_source = drive_source and not re.search(r"\b(?:logo|watermark|asset|template|soundtrack)\b",lower)
            if drive_source and UNSUPPORTED_DRIVE in lower:
                conflicts.append("source")
                reminders.append("Resolve unsupported Google Drive recording link; use a concrete authorized file.")
            for link in re.findall(r"https?://[^\s<>]+",line):
                try:
                    desc = resolve(link.rstrip(".,;)"))
                except (ValueError,BridgeError):
                    if drive_source and is_drive_link(link):
                        conflicts.append("source")
                        reminders.append("Resolve unsupported Google Drive recording link; use a concrete authorized file.")
                    continue
                if desc.platform in {"youtube","twitch"} or desc.platform == "google_drive" and drive_source:
                    add("source",desc.canonical_url)
                    found[-1]["explicit_alternative"] = explicit
        if re.search(r"\b(?:allowed|approved|permitted|source|stream|vod|interval|timestamps?|use only|clip only)\b",lower):
            for stamp in re.findall(rf"\b(?:from|after|starting at)\s+({CLOCK})\s+(?:onwards?|forward|to the end)\b",lower):
                add("range",[clock_ms(stamp),None])
            for start,end in SPAN.findall(line):
                a,b = clock_ms(start),clock_ms(end)
                if b <= a:
                    raise ValueError("Campaign source interval must end after it starts")
                add("range",[a,b])
        if re.search(r"\b(?:required|must|mandatory|minimum|at least|include|deliver|submit|exactly|use|hashtags?|tags?)\b",lower):
            if re.search(r"\b(?:captions?|subtitles?)\b",lower):
                for pos,words in (("upper","upper|top"),("middle","middle|center"),("lower","lower|bottom")):
                    if re.search(rf"\b(?:{words}) (?:captions?|subtitles?)\b|\b(?:captions?|subtitles?) (?:at |on )?(?:the )?(?:{words})\b",lower):
                        add("position",pos)
            if re.search(r"\b(?:vertical|portrait)\b",lower):
                add("aspect","9:16")
            if re.search(r"\b(?:horizontal|landscape)\b",lower):
                add("aspect","16:9")
            if re.search(r"\bsquare (?:video|format|clips?)\b",lower):
                add("aspect","1:1")
            for field, pattern in [("hashtags",r"(?<!\w)#[\w]+"),("mentions",r"(?<!\w)@[\w.]+")]:
                values = [v.rstrip(".") for v in re.findall(pattern,line)]
                if field=="mentions" and re.search(r"\b(?:bio|tag the show on each platform)\b",lower):
                    reminders.append("Verify account bio - "+line)
                    continue
                if len(values)>1 and re.search(r"\b(?:or|either)\b",lower):
                    reminders.append("Choose eligible post tags - "+line)
                    continue
                if values:
                    add(field,values)
            if m := re.search(r"\b(540|720|1080)p\b",lower):
                add("resolution",int(m[1]))
            if m := re.search(r"\b(?:deliver|submit|exactly)\s+([1-9]\d?|[1-4]\d\d|500)\s+clips?\b",lower):
                add("count",int(m[1]))
            if re.search(r"\bgameplay[- ]only\b",lower):
                add("layout","gameplay-only")
            if re.search(r"\b(?:facecam|streamer) (?:on |at )?(?:the )?top\b",lower):
                add("layout","facecam-gameplay")
        if re.search(r"\b(?:aspect|ratio|landscape|square)\b",lower):
            for ratio in ("16:9","1:1"):
                if ratio in lower.replace(" ",""):
                    add("aspect",ratio)
        if re.search(r"\b(?:duration|length|clips?|videos?)\b",lower):
            for direction,seconds in re.findall(r"\b(minimum|min|at least|maximum|max|at most|up to)(?: duration| length)?[: ]+(\d{1,3})\s*(?:seconds?|secs?|s)\b",lower):
                (minimum if direction in {"minimum","min","at least"} else maximum).append((int(seconds),line))
        if re.search(r"\b(?:resolution|video|format|size|vertical|horizontal|export|dimensions?)\b",lower):
            if dims := re.search(r"\b(540|720|960|1080|1280|1920)\s*[x\u00d7]\s*(540|720|960|1080|1280|1920)\b",lower):
                w,h=map(int,dims.groups())
                if min(w,h) in (540,720,1080) and (max(w,h)*9==min(w,h)*16 or w==h):
                    add("resolution",min(w,h))
                    add("aspect","9:16" if w<h else "16:9" if w>h else "1:1")
        match = re.search(r"\b(?:duration|length|clips?|videos?)\b.{0,40}?\b(\d{1,3})\s*(?:to|-)\s*(\d{1,3})\s*(?:seconds?|secs?|s)\b", lower)
        if match and not re.search(r"\b(?:hook|build[ -]?up|opening|intro|outro)\b",lower):
            lo, hi = map(int, match.groups())
            if 1 <= lo <= hi and lo <= 60:
                add("duration",[lo,min(60,hi)])
            else:
                conflicts.append("unsupported duration")
        if re.search(r"\b(?:aspect|ratio|vertical|portrait)\b", lower) and re.search(r"\b9\s*:\s*16\b", lower):
            add("aspect","9:16")
        if re.search(r"\b(?:captions|subtitles)\b", lower) and re.search(r"\b(?:required|must|mandatory|include|use)\b", lower):
            add("captions",True)
        if re.search(r"\bsubtitled\b", lower) and not re.search(r"\b(?:not|optional|avoid)\b", lower):
            if priority and not re.search(r"\b(?:example|may|can|could|sometimes|or|without)\b",lower):
                add("captions", True)
                found[-1]["evidence"] = priority+" (priority format) / "+line
            else:
                reminders.append("Review conditional subtitle requirement - " + line[:220])
    hooks = [p for p in priorities if p.startswith("Establish")]
    topics = list(dict.fromkeys(p for p in priorities if p not in hooks))
    guidance = ("Favor " + ", ".join(topics) + ". " if topics else "")
    if len(set(hooks)) == 1:
        guidance += hooks[0]
    elif hooks:
        reminders.append("Review different hook timings.")
    if len(set(buildup)) == 1:
        guidance += " "+buildup[0]
    elif buildup:
        reminders.append("Review different buildup timings.")
    if "cta" in {r["field"] for r in found} and not suggestions:
        reminders.append("Supply the approved on-screen call to action before rendering.")
    if minimum or maximum:
        lo = max([1]+[x for x,_ in minimum])
        hi = min([60]+[x for x,_ in maximum])
        if lo > hi:
            conflicts.append("duration")
        else:
            found.append(dict(field="duration",value=[lo,hi],evidence=" / ".join(v for _,v in minimum+maximum)[:500]))
    unique = {}
    source_rows = [row for row in found if row["field"] == "source"]
    alternatives = list(dict.fromkeys(row["value"] for row in source_rows))
    if len(alternatives) > 1 and all(row["explicit_alternative"] for row in source_rows):
        # Only explicitly enumerated alternatives may be unioned. Without a
        # source association, a timestamp constraint is ambiguous.
        if any(row["field"] == "range" for row in found):
            conflicts.append("range")
        unique["sources"] = dict(field="sources",value=alternatives,
            evidence=" / ".join(row["evidence"] for row in source_rows)[:500],
            source_options=source_rows)
        reminders.append("Select one listed campaign recording and confirm its individual source rights.")
        found = [row for row in found if row["field"] != "source"]
    for row in found:
        row.pop("explicit_alternative",None)
        field = row["field"]
        if field in unique and field in {"hashtags","mentions"}:
            unique[field].setdefault("evidence_items", [
                {k: unique[field][k] for k in ("evidence", "locator", "sha256") if k in unique[field]}
            ]).append({k: row[k] for k in ("evidence", "locator", "sha256") if k in row})
            unique[field]["value"] = list(dict.fromkeys(unique[field]["value"]+row["value"]))
            unique[field]["evidence"] = (unique[field]["evidence"]+" / "+row["evidence"])[:500]
        elif field in unique and unique[field]["value"] != row["value"]:
            conflicts.append(field)
        else:
            unique[field] = row
    if ambiguous_social:
        unique.pop("post_caption",None)
    if "range" in unique and "source" not in unique:
        conflicts.append("range")
    if "ai" in unique and re.search(r"\bai(?: editing)? (?:is )?(?:allowed|permitted)\b",brief,re.I):
        conflicts.append("ai")
    result = {"selected_format":chosen_format, "creator_first":creator_first, "creators":list(dict.fromkeys(creators))[:100],"guidance": guidance.strip(), "cta_options":list(dict.fromkeys(suggestions))[:10],
            "review":list(dict.fromkeys(reminders)), "settings": [v for k, v in unique.items() if k not in conflicts],
            "conflicts": sorted(set(conflicts)), "brief": brief,
            "notice": "Review the proposed rules and any missing terms. Campaign exports are private drafts."}
    from .campaign import draft
    # Recommendations are deliberately kept outside the imported rules and evidence.
    if chosen_format and re.fullmatch(r"episode clips?",chosen_format,re.I) and not conflicts:
        suggestions = {"resolution":1080, "layout":"fit", "caption_style":"minimal"}
        result["studio_defaults"] = {k:v for k,v in suggestions.items() if k not in unique}
    return {**result,"profile":draft(result,url)}


def apply_video_settings(result, manual):
    """Apply the same document proposals to trusted local jobs without uploading the source."""
    if result["conflicts"]:
        raise ValueError("Conflicting campaign requirements: "+", ".join(result["conflicts"]))
    settings = {**result.get("studio_defaults",{}), **manual}
    mapping = {"position":"caption_position","audio":"audio_profile","title":"onscreen_title",
               "aspect":"aspect","count":"clips","resolution":"resolution","layout":"layout","captions":"captions"}
    for item in result["settings"]:
        key, value = item["field"],item["value"]
        if key in mapping:
            settings[mapping[key]] = value
        elif key=="effects" and value is False:
            settings["cue"]="off"
        elif key=="duration":
            lo,hi = (v*1000 for v in value)
            settings.update(min_ms=lo,max_ms=hi,campaign_min_ms=lo,campaign_max_ms=hi,preferred_ms=None)
        elif key=="range":
            settings["source_start_ms"],settings["source_end_ms"]=value
        elif key=="cta":
            if not value:
                settings.update(closing_cta="",alternate_ctas=[])
            elif not settings.get("closing_cta") and result["cta_options"]:
                settings.update(closing_cta=result["cta_options"][0],alternate_ctas=result["cta_options"][1:])
    if result.get("guidance"):
        settings["instructions"] = "\n".join(filter(None,[settings.get("instructions"),result["guidance"]]))
    return settings


def import_page(url):
    with open_media(url, timeout=12) as (response, final_url):
        kind = response.getheader("Content-Type", "").lower()
        if "text/html" not in kind and "text/plain" not in kind:
            raise ValueError("The campaign page is not readable HTML or text. Paste the brief instead.")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Campaign page is too large. Paste the relevant brief instead.")
    page = TextPage()
    page.feed(data.decode("utf-8", "replace"))
    text = "\n".join(line.strip() for line in "".join(page.parts).splitlines() if line.strip())[:50000]
    result = extract(text, final_url)
    if not result["settings"] and not result["review"] and not result["conflicts"]:
        raise ValueError("No readable campaign rules on this page. It may require sign-in or load its brief dynamically.")
    return {**result, "source_url": final_url}
