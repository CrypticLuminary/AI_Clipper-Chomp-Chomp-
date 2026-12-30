"""Multimodal llama.cpp and resumable offline review for the story editor."""
from __future__ import annotations

import base64
from functools import cached_property
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

from .artifacts import artifact_key, digest_file, staged_file, write_json
from .director.provider import Response
from .evidence_clock import enabled, delivery_receipt, response_receipt, degraded_receipt
from .editorial import _LocalRedirectHandler


class LocalDirector:
    """Single-model llama-server, restricted to loopback with redirects disabled."""

    timeline = True

    def __init__(self, port=18941, *, embeddings=None, runtime_backend=None, runtime_executable=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("Invalid llama.cpp port")
        self.runtime_backend = runtime_backend if runtime_backend in {"cuda", "cpu"} else None
        self.runtime_executable = Path(runtime_executable) if self.runtime_backend and runtime_executable else None
        if self.runtime_backend and self.runtime_executable is None:
            raise ValueError("Managed editor runtime identity is missing")
        self.ranker = None
        self.dialogue_cache = None
        self.cache_hits = 0
        self.checkpoint = Path(__file__).with_name("assets") / "story-dialogue-v1.json"
        if embeddings:
            from .story_ranker import DialogueRanker
            self.ranker = DialogueRanker(embeddings).load(self.checkpoint)
        self.base = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}), _LocalRedirectHandler())

    def cache_dialogue(self, folder, size, runtime):
        """Only the Studio worker that verifies a local model may enable reuse."""
        from .local_runtime import PAIRS
        identity = [PAIRS[size], digest_file(runtime)]
        if self.runtime_backend:
            identity.append(self.runtime_identity)
        self.dialogue_cache = (Path(folder),artifact_key(identity))

    @cached_property
    def runtime_identity(self):
        if not self.runtime_backend:
            return None
        return {"backend": self.runtime_backend, "executable_sha256": digest_file(self.runtime_executable)}

    def _decision_path(self,payload):
        if not self.dialogue_cache or not getattr(self,"source_id",None):
            return None
        folder,runtime = self.dialogue_cache
        # Preserve grammar and message order: field order affects decoding.
        request = json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        return folder / (artifact_key(["dialogue-v1",runtime,self.source_id,request])+".json")

    def request(self, path, timeout, payload=None):
        data = json.dumps(payload, allow_nan=False).encode() if payload else None
        req = Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=timeout) as response:
            return json.loads(response.read(1_000_000))

    @cached_property
    def fingerprint(self):
        try:
            models = self.request("/v1/models", 4)["data"]
            if len(models) != 1 or not isinstance(models[0]["id"], str):
                raise ValueError("Expected one local model")
            return {"provider": "llama.cpp", "model": models[0]["id"], "version": 8,
                    "dialogue_model": digest_file(self.checkpoint) if self.ranker else None,
                    **({"managed_runtime": self.runtime_identity} if self.runtime_backend else {})}
        except (TypeError, KeyError, ValueError, OSError) as exc:
            raise ValueError("Start a multimodal llama.cpp server on " + self.base + " before using Local.") from exc

    def complete_structured_frames(self, prompt, contract, images, *, timeout):
        import copy
        contract = copy.deepcopy(contract)
        has_images = bool(images)
        parts = []
        data = None
        if '{"central"' in prompt:
            instruction, raw = prompt.split('{"central"', 1)
            data = json.loads('{"central"' + raw)
            frames = data.pop("frames", {})
            speech = data.pop("speech", {})
            detail = data.pop("detail", None)
            if len(frames) + int(bool(detail)) != len(images):
                raise ValueError("Video timeline mismatch")
            if detail and (detail["frame"] not in frames or
                           detail["image_index"] != list(frames).index(detail["frame"]) + 1):
                raise ValueError("Video detail mismatch")
            # A past-tense account is not proof of an event on screen.
            parts.append({"type":"text", "text": instruction +
                          "Watch this ordered sequence. Distinguish what is said from what is shown. "
                          "A story about something that happened earlier is a spoken anecdote. "
                          "Do not claim to hear sounds or see events described only in speech.\n"})
            pending = list(speech.items())
            def lines(at):
                text = ""
                while pending and pending[0][1][0] <= at:
                    name, (a,b,words,speaker) = pending.pop(0)
                    text += f"{name} {a}-{b} {speaker or ''}: {words}\n"
                return text
            timeline = iter(images)
            def add_image():
                img = next(timeline)
                url = "data:image/png;base64," + base64.b64encode(img).decode("ascii")
                parts.append({"type":"image_url","image_url":{"url":url}})
            for key,(at,_) in frames.items():
                parts.append({"type":"text","text":lines(at) + f"{key} at {at}ms\n"})
                add_image()
                if detail and key == detail["frame"]:
                    parts.append({"type":"text","text":f"{key} {detail['region']} crop, same instant.\n"})
                    add_image()
            prompt = lines(float("inf")) + "\n" + json.dumps(data, ensure_ascii=False)
            if frames and "events" in data:
                prompt += "\nFrame clock in ms: " + " ".join(f"{k}={v[0]}" for k,v in frames.items())
            if speech and frames:
                prompt += "\nDialogue recap (an anecdote or joke is valid without a matching on-screen action):\n"
                prompt += "\n".join(f"{k} {v[0]}-{v[1]} {v[2]}" for k,v in speech.items())
            prompt += "\nUse concrete specifics. Cite the actual words for a verbal beat or visible objects for a visual beat. Avoid generic descriptions."
            images = []
            fields = next(iter(contract["properties"].values()))["items"]["properties"]
            if "windows" in data:
                fields["payoff"] = {"type":"string","enum":[*speech,""]}
            elif "events" in data:
                fields["event"] = {"type":"string","enum":list(data["events"])}
                for field in ("setup","turn","payoff","end"):
                    fields[field] = {"type":"string","enum":[*speech,*frames,""]}
            else:
                a,b = data["central"]
                fields["turn"] = {"type":"string","enum":[k for k,v in {**speech,**frames}.items() if a <= v[0] < b]}
        for img in images:
            url = "data:image/png;base64," + base64.b64encode(img).decode("ascii")
            parts.append({"type": "image_url", "image_url": {"url": url}})
        # Grammar restricts decoding but llama.cpp does not explain the grammar to the model.
        # Keep the decision request after all contact sheets, next to the generation point.
        key = contract["required"][0]
        item = contract["properties"][key]["items"]
        instruction = ""
        if key == "events":
            instruction = ("Read through the ending first. Rank the most interesting change first even if it occurs late. Then consider another "
                           "distinct story. Give ordinary or unclear activity interest 1 or 2. "
                           "Check dialogue for reversals, irony, punchlines and reactions even if the "
                           "screen is static. Ignore counters, HUD numbers, badges and chat overlays unless explicitly "
                           "the topic of speech. Compare the main subject before and after a visual change. "
                           "Use an actual T or F ID as turn. ")
            contract = {**contract, "properties": {key: {**contract["properties"][key], "minItems": 1, "maxItems": 3}}}
        elif key == "choices":
            instruction = ("Return ONE editorial verdict. First describe the strongest story with concrete details "
                           "from the dialogue. Compare the edges and pick the W ID that includes the entire exchange "
                           "and ends on the resolution. Prefer a clear conflict or reversal over lyrics or filler. "
                           "Copy the last T ID of that window as payoff. Quality 3-5 requires a standalone story. "
                           "If none qualify, select reject with quality 1 and explain why. ")
        elif key == "edits":
            spoken = data and not frames and all(e.get("turn_id") in speech for e in data["events"].values())
            if spoken:
                instruction = ("Return one edit per DISTINCT story. Use only the event ID corresponding to "
                               "its strongest turn. Omit all other IDs for the same story. Cover the full exchange. ")
                fields["turn"] = {"type":"string","enum":[e["turn_id"] for e in data["events"].values()]+[""]}
            else:
                instruction = ("Give exactly one edit verdict per supplied event, starting with E0. "
                               "In story describe only directly observable changes between the cited frames. "
                               "Do not infer unseen motion between frames, intent or emotion. "
                               "If the face stays similar, omit the reaction. Verify the result against the last frame. ")
            count = len(data["events"]) if data else 1
            contract = {**contract, "properties": {key: {**contract["properties"][key],
                                                          "minItems": 1 if spoken else count, "maxItems": count}}}
        parts.append({"type": "text", "text": prompt + "\n" + instruction +
                      "Return JSON with array " + key + ". Each entry has fields " +
                      json.dumps({k: v if len(v.get("enum", [])) < 7 else "one evidence ID" for k,v in item["properties"].items()}, separators=(",", ":"))})
        payload = {"model": self.fingerprint["model"], "messages": [{"role": "user", "content": parts}],
                   "temperature": 0, "max_tokens": 1600, "response_format": {"type": "json_schema",
                   "json_schema": {"name": "editor", "strict": True, "schema": contract}}}
        receipt = None
        if enabled():
            try:
                receipt = delivery_receipt(payload)
            except InterruptedError:
                raise
            except Exception as exc:
                receipt = degraded_receipt("chomp-delivery/1", exc)
                receipt["server_processed_media"] = None
        try:
            cached = self._decision_path(payload) if not has_images and key in ("events","choices") else None
            if cached:
                try:
                    saved = json.loads(cached.read_text(encoding="utf-8"))
                    decision = saved["decision"]
                    if saved["hash"]==artifact_key([cached.stem,decision]) and isinstance(decision,dict):
                        self.cache_hits += 1
                        return Response("response_received",decision=decision,usage={"cache_hit":True}, delivery=response_receipt(receipt, state="local_cache_hit"))
                except (OSError,TypeError,ValueError,KeyError):
                    pass
            result = self.request("/v1/chat/completions", timeout, payload)
            choice = result["choices"][0]
            if choice.get("finish_reason") != "stop":
                return Response("incomplete_response", delivery=response_receipt(receipt, result, state="server_response"))
            decision = json.loads(choice["message"]["content"])
            if cached and isinstance(decision,dict) and isinstance(decision.get(key),list) and decision[key]:
                try:
                    write_json(cached,{"decision":decision,"hash":artifact_key([cached.stem,decision])})
                except OSError:
                    pass  # Failure to cache must never discard a completed inference.
            return Response("response_received",decision=decision,usage=result.get("usage"),
                            delivery=response_receipt(receipt, result, state="server_response"))
        except TimeoutError:
            return Response("timeout", delivery=response_receipt(receipt, state="timeout_unknown_delivery"))
        except OSError:
            return Response("provider_error", delivery=response_receipt(receipt, state="provider_error_unknown_delivery"))
        except (TypeError, AttributeError, KeyError, IndexError, ValueError):
            return Response("invalid_response", delivery=response_receipt(receipt, state="invalid_response"))


class ReviewFolder:
    """Exchange evidence with an offline reviewer, keyed by the actual inputs."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.pending = []

    @property
    def fingerprint(self):
        answers = sorted((p.parent.name, digest_file(p)) for p in self.folder.glob("*/answer.json"))
        return {"provider": "offline_review", "answers": artifact_key(answers)}

    def complete_structured_frames(self, prompt, contract, images, *, timeout):
        payload = {"prompt": prompt, "schema": contract, "images": [sha256(i).hexdigest() for i in images]}
        key = artifact_key(payload)
        dest = self.folder / key
        answer = dest / "answer.json"
        if answer.is_file():
            reply = json.loads(answer.read_text(encoding="utf-8-sig"))
            if not isinstance(reply, dict) or reply.get("packet") != key:
                raise ValueError("Wrong review packet")
            return Response("response_received", decision=reply.get("decision"))
        for i, image in enumerate(images):
            with staged_file(dest / f"sheet-{i}.png") as temp:
                temp.write_bytes(image)
                temp.replace(dest / f"sheet-{i}.png")
        write_json(dest / "request.json", {"packet": key, **payload})
        self.pending.append(dest)
        return Response("pending_review")

