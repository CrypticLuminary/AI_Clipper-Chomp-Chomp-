"""Conservative dialogue continuity checks on the actual exported interval."""
import re


def continues(left, right, *, max_gap=550):
    return (0 <= right[0] - left[1] <= max_gap
            and not left[2].rstrip().endswith((".", "!", "?", "…"))
            and right[2].lstrip()[:1].islower())


def edge_warnings(segments, start, end):
    speech = [(s.start_ms, s.end_ms, s.text.strip()) for s in segments if s.text.strip()]
    inside = [i for i, (a, b, _) in enumerate(speech) if a < end and b > start]
    if not inside:
        return []
    first, last = inside[0], inside[-1]
    warnings = []
    # A short hesitation merits a listening check even when the pause is
    # long enough to allow a cut in the automatic window menu.
    if first and continues(speech[first-1], speech[first], max_gap=900):
        warnings.append("Opening may be mid-sentence. Check the preceding line.")
    if last+1 < len(speech) and continues(speech[last], speech[last+1], max_gap=900):
        warnings.append("Dialogue continues past the cut. Check the next line before export.")
    opening, reply = speech[first], speech[last]
    if opening[2].endswith("?") and reply[0] - opening[1] > 8000:
        if re.match(r"^(?:yes|yeah|no|nope|i mean|okay|ok)\b", reply[2], re.I):
            warnings.append("The final reply may answer a later question. Check the exchange in context.")
    return warnings


def windows(speech, events, bounds, preferred):
    """Offer at most four independent, continuous cuts per nomination.

    Long pauses are soft boundaries. Never cross a stronger internal pause in
    preference to a nearby clean edge simply to hit the target duration.
    """
    lines = list(speech.items())
    menu = {}
    for event, proposal in events.items():
        hit = next((i for i,(key,_) in enumerate(lines) if key == proposal["turn_id"]), None)
        if hit is None:
            continue
        choices = []
        for first in range(hit + 1):
            opening, a = lines[first]
            if first and continues(lines[first-1][1], a):
                continue
            if lines[hit][1][1] - a[0] > bounds[1]:
                continue
            lead = a[0] - lines[first-1][1][1] if first else 0
            biggest = 0
            for last in range(first+1, len(lines)):
                closing, b = lines[last]
                length = b[1] - a[0]
                if length > bounds[1]:
                    break
                biggest = max(biggest, b[0] - lines[last-1][1][1])
                if last < hit or length < bounds[0]:
                    continue
                if last+1 < len(lines) and continues(b, lines[last+1][1]):
                    continue
                if b[2].rstrip().endswith("?"):
                    continue
                if a[2].rstrip().endswith("?") and b[0]-a[1] > 8000 and re.match(
                        r"^(yes|yeah|no|nope|i mean|okay|ok)\b", b[2].strip(), re.I) and len(b[2].split()) <= 3:
                    continue
                tail = lines[last+1][1][0]-b[1] if last+1 < len(lines) else 0
                cost = abs(length-preferred)/2000 + max(0, biggest-1400)/350
                cost -= (min(lead,1800) + min(tail,1800))/550
                cost += (first == hit)*3 + (last == hit)*2
                cost += 4 * (not b[2].rstrip().endswith((".", "!", "…")))
                if a[2].rstrip().endswith("?"):
                    cost -= 2
                choices.append((cost, opening, closing))
        chosen = []
        for cost, start, end in sorted(choices):
            if len(chosen) >= 4:
                break
            if any(s == start and abs(speech[e][1]-speech[end][1]) < 2400 for s,e in chosen):
                continue
            chosen.append((start,end))
            menu[f"W{len(menu)}"] = [event,start,proposal["turn_id"],end]
    return menu
