"use strict";

const by = id => document.getElementById(id);
const input = id => by(id).value.trim();
const number = (id, fallback = null) => input(id) === "" ? fallback : Number(input(id));
const ms = id => number(id) === null ? null : Math.round(1000 * number(id));
const terminal = new Set(["completed", "partial", "failed", "cancelled"]);
const state = { token: "", presets: {}, job: null, rendered: null, edit: null, upload: new Map(), inspected: null };
const names = {resolving_source:"Resolving source", acquiring_media:"Acquiring media", processing_source:"Checking source",
  reading_transcript:"Reading transcript", optimizing_boundaries:"Optimizing boundaries", preparing_review:"Preparing review"};
const pretty = value => names[value] || String(value || "").replaceAll("_", " ").replace(/^\w/, c => c.toUpperCase());
const sec = value => Number.isFinite(value) ? (value/1000).toFixed(3).replace(/\.?0+$/, "") : "—";

function el(kind, text, css) {
  const node = document.createElement(kind);
  if (text !== undefined) node.textContent = text;
  if (css) node.className = css;
  return node;
}

function announce(message, failed = false, target = "form-message") {
  by(target).textContent = message;
  by(target).classList.toggle("error", failed);
}

async function request(path, options = {}) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error?.message || "This operation could not complete.");
  return data;
}

function post(path, data) {
  return request(path, {method:"POST", headers:{"Content-Type":"application/json", "X-Chomp-Local":state.token},
    body:JSON.stringify(data)});
}

async function upload(file) {
  if (!file) return null;
  if (state.upload.has(file)) return state.upload.get(file);
  const result = await request("/api/uploads", {method:"POST", headers:{"Content-Type":"application/octet-stream",
    "X-Filename":encodeURIComponent(file.name), "X-Chomp-Local":state.token}, body:file});
  state.upload.set(file, result.id);
  return result.id;
}

function button(text, action) {
  const node = el("button", text, "secondary");
  node.type = "button";
  node.addEventListener("click", async () => {
    node.disabled = true;
    try { await action(); } catch (error) { announce(error.message, true, "result-note"); }
    finally { node.disabled = false; }
  });
  return node;
}

function link(text, url) {
  const node = el("a", text, "secondary");
  node.href = url;
  return node;
}

async function inspectSource() {
  const url = input("source-url");
  if (!url) return announce("Enter a Twitch or YouTube URL.", true);
  const area = by("source-info");
  area.hidden = false;
  area.replaceChildren(el("p", "Resolving source…"));
  try {
    const result = await post("/api/source", {source:url});
    if (url !== input("source-url")) return;
    const s = result.source;
    state.inspected = {url:input("source-url"), live:s.live_status === "live"};
    const summary = el("div", undefined, "source-summary");
    if (s.thumbnail) {
      const img = el("img");
      img.src = s.thumbnail.replace("{width}", "320").replace("{height}", "180");
      img.alt = "";
      summary.append(img);
    }
    const meta = el("div");
    meta.append(el("strong", s.title || s.canonical_url || pretty(s.platform)));
    meta.append(el("p", [s.channel?.title || s.channel?.login, pretty(s.live_status),
      s.duration_ms ? sec(s.duration_ms) + " s" : null].filter(Boolean).join(" · ")));
    summary.append(meta);
    const live = s.live_status === "live";
    if (live && !by("video-file").files.length) setMode("live");
    if (s.live_status === "completed" && !input("feed-url")) setMode("recording");
    area.replaceChildren(summary, el("p", live ? "Live broadcast. Attach a creator HLS feed to capture clips." :
      s.platform === "youtube" ? "Import a permitted recording directly or attach your original file." :
      "Attach a creator original to render clips. The share link provides source information and platform playback."));
    const actions = el("div", undefined, "inline");
    if (s.canonical_url) {
      const watch = link("Watch on " + (s.platform === "youtube" ? "YouTube" : "Twitch"), s.canonical_url);
      watch.target = "_blank";
      watch.rel = "noopener noreferrer";
      actions.append(watch);
    }
    if (live) actions.append(button("Monitor live status", async () => {
      const result = await post("/api/jobs", {kind:"monitor", source:s.canonical_url, live_seconds:number("live-seconds",300),
        confirmed:true, rights_ref:"Public platform metadata monitoring only"});
      await selectJob(result.id);
    }));
    area.append(actions);
    if (result.metadata_error) area.append(el("p", result.metadata_error.message));
    if (result.embed) {
      const show = button("Open source player", () => {
        const frame = el("iframe");
        frame.src = result.embed.url;
        frame.title = "Original platform player";
        frame.allow = "fullscreen; encrypted-media; picture-in-picture";
        frame.allowFullscreen = true;
        show.hidden = true;
        area.append(frame);
        if (s.platform === "youtube") area.append(el("p",
          "If the embedded player says the video is unavailable, use the Watch on YouTube link above."));
      });
      actions.prepend(show);
    }
  } catch (error) { area.replaceChildren(el("p", error.message, "error")); }
}

function requirements() {
  return {allow_overlap:by("overlap").checked, use_yolox:input("count-mode")==="EXACT" && by("yolox").checked, clips:number("clip-count"), mode:input("count-mode"), min_ms:ms("duration-min"), max_ms:ms("duration-max"),
    preferred_ms:ms("duration-pref"), campaign_min_ms:ms("campaign-min"), campaign_max_ms:ms("campaign-max"),
    aspect:input("aspect"), resolution:number("resolution"), layout:input("layout"), captions:by("captions").checked,
    audio_profile:input("audio"), audio_stream:number("audio-track", 0), hardware:input("hardware"),
    instructions:input("instructions"), reasoning_calls:number("reasoning-calls"),
    source_start_ms:ms("source-start"), source_end_ms:ms("source-end")};
}

async function submit(event) {
  event.preventDefault();
  const start = by("start-job");
  start.disabled = true;
  const kind = document.querySelector("input[name=source-mode]:checked").value;
  try {
    if (kind === "live" && !input("feed-url")) {
      throw new Error("Add a creator-authorized HLS playlist. Use Monitor live status for a platform URL without a feed.");
    }
    let youtube = false;
    if (kind === "recording" && input("source-url") && !by("video-file").files.length &&
        !input("media-url") && !by("twitch-download").checked) {
      const host = new URL(input("source-url")).hostname.toLowerCase();
      youtube = /^(?:(?:www|m)\.)?(?:youtube\.com|youtu\.be)$/.test(host);
      if (/^(?:(?:www|m)\.)?twitch\.tv$/.test(host) || host === "clips.twitch.tv")
        throw new Error("Attach the creator's original recording or an authorized HTTPS file to render this source.");
    }
    const control = requirements();
    await post("/api/requirements", control);
    announce(kind === "recording" ? "Preparing the recording…" : "Starting live capture…");
    const original = kind === "recording" ? await upload(by("video-file").files[0]) : null;
    const transcript = kind === "recording" ? await upload(by("transcript-file").files[0]) : null;
    const result = await post("/api/jobs", {kind, source:input("source-url") || null,
      media_url:kind === "recording" ? input("media-url") || null : null, upload:original, transcript_upload:transcript,
      feed_url:kind === "live" ? input("feed-url") || null : null, live_seconds:number("live-seconds", 300),
      rights_ref:input("rights-ref"), confirmed:by("permission").checked,
      asr_device:input("asr-device"), provider_model:input("provider-model") || null,
      provider_confirmed:by("provider-confirmed").checked, requirements:control,
      youtube_download:youtube, transcribe:kind === "live" || by("transcribe").checked,
      twitch_download:kind === "recording" && by("twitch-download").checked});
    announce("Job submitted.");
    await selectJob(result.id);
    by("activity").scrollIntoView({behavior:"smooth",block:"start"});
  } catch (error) { announce(error.message, true); }
  finally { start.disabled = false; }
}

async function jobs() {
  const data = await request("/api/jobs");
  by("jobs").replaceChildren(...data.jobs.filter(j => j.kind !== "revision").slice(0, 10).map(j => {
    const node = button(j.label, () => selectJob(j.id));
    node.append(el("small", pretty(j.status)));
    node.setAttribute("aria-current", String(j.id === state.job));
    return node;
  }));
}

async function selectJob(id) {
  state.job = id;
  history.replaceState(null, "", "?job=" + id + location.hash);
  state.rendered = null;
  by("clip-list").replaceChildren();
  by("download-all").hidden = true;
  by("result-tools").hidden = true;
  by("clip-filter").value = "all";
  by("result-note").textContent = "Clips will appear here after rendering.";
  await refresh();
  await jobs();
}

async function refresh() {
  if (!state.job) return;
  const id = state.job;
  const data = await request("/api/jobs/" + id);
  if (id !== state.job) return;
  const details = data.progress || {};
  const errorText = typeof data.error === "string" ? data.error : data.error?.message;
  let message = errorText || [
    details.current_clip ? "Rendering " + details.current_clip + " of " + details.selected : null,
    details.source_ms !== undefined ? "Scanned " + Math.floor(details.source_ms/60000) + " min" : null,
    details.candidates !== undefined ? details.candidates + " candidates" : null,
    details.investigated !== undefined ? details.investigated + " investigated" : null,
    details.ingested_chunks !== undefined ? details.ingested_chunks + " chunks" : null,
    details.live_status ? "Stream " + pretty(details.live_status).toLowerCase() : null,
    data.kind === "monitor" ? "Metadata only" : null,
    details.bytes_received ? (details.bytes_received / (1024*1024)).toFixed(1) + " MiB received" : null,
    (details.produced ?? data.produced) !== undefined ? (details.produced ?? data.produced) + " clips produced" : null,
  ].filter(Boolean).join(" · ");
  if (!message) message = data.label;
  by("status").replaceChildren(el("strong", pretty(data.stage)), el("p", message, data.error ? "error" : ""));
  by("cancel-job").hidden = terminal.has(data.status);
  by("retry-job").hidden = !terminal.has(data.status);
  by("events").replaceChildren(...data.events.slice(-8).map(event => el("li", pretty(event.stage))));
  if (terminal.has(data.status) && state.rendered !== id) {
    state.rendered = id;
    if (data.kind === "monitor" && data.status === "completed")
      announce(data.monitor_summary, false, "result-note");
    else if (data.status === "completed" || data.status === "partial") await renderClips(id);
    else announce(errorText || "This job has no completed exports.", Boolean(data.error), "result-note");
    await jobs();
  }
}

async function renderClips(id) {
  const data = await request("/api/jobs/" + id + "/clips");
  if (state.job !== id) return;
  by("download-all").hidden = !data.clips.some(c => c.has_video);
  by("download-all").href = "/api/jobs/" + id + "/zip";
  const suffix = data.count_result?.shortfall ? " · Shortfall " + data.count_result.shortfall + ". " + data.count_result.explanation : "";
  announce(data.clips.length ? data.clips.length + " clips ready for review" + suffix :
    "No candidates met the requirements." + suffix, false, "result-note");
  if (data.count_result?.reserve_cuts) by("result-note").append(" Includes " + data.count_result.reserve_cuts + " fallback cuts.");
  if (data.analysis_warnings?.length) by("result-note").append(" " + data.analysis_warnings.join(" "));
  by("result-tools").hidden = !data.clips.length;
  const draw = () => {
    const filter = input("clip-filter");
    const items = data.clips.filter(c => {
      const model = ["batch_director","batch_minilm","batch_yolox","evolution_director_verified"].includes(c.ranking_method);
      return filter === "all" || (filter === "model") === model;
    });
    if (input("clip-sort") === "time") items.sort((a,b) => a.start_ms-b.start_ms);
    by("clip-list").replaceChildren(...items.map(c => clipCard(id,c)));
    if (!items.length && data.clips.length) by("clip-list").append(el("p","No clips match this filter."));
  };
  by("clip-sort").onchange = by("clip-filter").onchange = draw;
  draw();
}

function clipCard(id, clip) {
  const card = el("article", undefined, "clip-card");
  const root = "/api/jobs/" + id + "/clips/" + clip.index + "/";
  if (clip.has_video) {
    const video = el("video");
    video.controls = true;
    video.preload = "none";
    video.playsInline = true;
    video.src = root + "play" + (clip.revision ? "?revision=" + clip.revision : "");
    video.setAttribute("aria-label", clip.title || "Clip " + clip.index);
    card.append(video);
  }
  const text = el("div");
  text.append(el("h3", clip.title || "Clip " + clip.index));
  text.append(el("p", sec(clip.start_ms) + "–" + sec(clip.end_ms) + " s · " +
    sec(clip.media_duration_ms ?? clip.end_ms - clip.start_ms) + " s" +
    (clip.width && clip.height ? " · " + clip.width + "×" + clip.height : "")));
  const label = clip.visual_disposition === "NEEDS_FRAMING" ? "Framing diagnostic · reframe the clip" :
    clip.revision ? "Manual revision · review again" :
    clip.ranking_method === "batch_director" ? "Codex story selection" :
    clip.ranking_method === "batch_minilm" ? "MiniLM dialogue selection" :
    clip.ranking_method === "batch_dialogue" ? "Dialogue timing" :
    clip.ranking_method === "batch_yolox" ? "YOLOX subject interruption" :
    clip.ranking_method === "batch_signal" ? "Activity cue · check the story" :
    clip.ranking_method === "batch_reserve" ? "Count fallback · check for a highlight" :
    clip.ranking_method === "evolution_director_verified" ? "Model-verified · human review pending" : "Local review";
  text.append(el("p", label, "method"));
  if (clip.description) text.append(el("p", clip.description.slice(0, 340)));
  if (clip.reason) text.append(el("p", clip.reason));
  if (clip.warnings?.length) text.append(el("p", clip.warnings.join(" "), "warning"));
  const actions = el("div", undefined, "clip-actions");
  if (clip.has_video) actions.append(link("Download MP4", root + "download"));
  actions.append(button("Trim and reframe", () => editClip(id, clip)));
  for (const [text, decision] of [["Approve","approve"],["Reject","reject"]]) {
    actions.append(button(text, async () => {
      await post(root + "feedback", {decision});
      await renderClips(id);
    }));
  }
  text.append(actions);
  if (clip.feedback) text.append(el("p", "Saved feedback · " + pretty(clip.feedback.decision), "feedback-note"));
  card.append(text);
  return card;
}

const canvas = by("frame-canvas");

function editClip(id, clip) {
  state.edit = {id, clip, image:null, start:null, rects:{}};
  by("edit-start").value = clip.start_ms / 1000;
  by("frame-time").value = clip.start_ms / 1000;
  by("edit-end").value = clip.end_ms / 1000;
  canvas.hidden = true;
  announce("", false, "edit-error");
  announce("Drag on the frame to mark a region.", false, "region-note");
  by("edit-dialog").showModal();
}

async function loadFrame() {
  const edit = state.edit;
  by("load-frame").disabled = true;
  try {
    const at = input("frame-time") === "" ? edit.clip.start_ms : ms("frame-time");
    const response = await fetch("/api/jobs/" + edit.id + "/clips/" + edit.clip.index + "/frame?at_ms=" + at);
    if (!response.ok) throw new Error("The original source frame is unavailable.");
    edit.width = Number(response.headers.get("X-Source-Width"));
    edit.height = Number(response.headers.get("X-Source-Height"));
    edit.frameAt = Number(response.headers.get("X-Source-Time-Ms"));
    edit.sourceId = response.headers.get("X-Source-Id");
    edit.rects = {};
    const blob = URL.createObjectURL(await response.blob());
    try {
      const img = new Image();
      img.src = blob;
      await img.decode();
      edit.image = img;
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      canvas.hidden = false;
      paint();
    } finally { URL.revokeObjectURL(blob); }
  } catch (error) { announce(error.message, true, "edit-error"); }
  finally { by("load-frame").disabled = false; }
}

function point(event) {
  const box = canvas.getBoundingClientRect();
  return [(event.clientX-box.left)/box.width,(event.clientY-box.top)/box.height].map(x => Math.max(0,Math.min(1,x)));
}

function paint(current) {
  const ctx = canvas.getContext("2d");
  const edit = state.edit;
  if (!edit?.image) return;
  ctx.drawImage(edit.image, 0, 0);
  const rect = current && edit.start ? {
    [input("region-type")]: [edit.start[0],edit.start[1],current[0]-edit.start[0],current[1]-edit.start[1]]
  } : {};
  for (const [name,bounds] of Object.entries({...edit.rects,...rect})) {
    ctx.strokeStyle = ["facecam_roi", "streamer_anchor"].includes(name) ? "#d9fa73" : name === "protected_hud_roi" ? "#ffbc84" : "#a5b9ff";
    ctx.lineWidth = 3;
    ctx.strokeRect(bounds[0]*canvas.width,bounds[1]*canvas.height,bounds[2]*canvas.width,bounds[3]*canvas.height);
  }
}

canvas.addEventListener("pointerdown", event => {
  state.edit.start = point(event);
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", event => paint(point(event)));
canvas.addEventListener("pointercancel", () => { if (state.edit) state.edit.start = null; paint(); });
canvas.addEventListener("pointerup", event => {
  const edit = state.edit;
  if (!edit?.start) return;
  const [x,y] = point(event), [ox,oy] = edit.start;
  if (Math.abs(x-ox) > .02 && Math.abs(y-oy) > .02) {
    edit.rects[input("region-type")] = [Math.min(x,ox),Math.min(y,oy),Math.abs(x-ox),Math.abs(y-oy)];
    const labels = {streamer_anchor: "Streamer face anchor", facecam_roi: "Fixed streamer region",
      protected_hud_roi: "Protected HUD", gameplay_roi: "Gameplay region"};
    announce(Object.keys(edit.rects).map(key => labels[key]).join(" · ") + " selected.",
      false, "region-note");
  }
  edit.start = null;
  paint();
});

by("edit-form").addEventListener("submit", async event => {
  event.preventDefault();
  const edit = state.edit;
  by("revise").disabled = true;
  try {
    const payload = {start_ms:ms("edit-start"), end_ms:ms("edit-end")};
    for (const [name, bounds] of Object.entries(edit.rects)) {
      const box = bounds.map((x,i) => Math.floor(x * (i % 2 === 0 ? edit.width : edit.height)));
      payload[name] = name === "streamer_anchor" ? {at_ms: edit.frameAt, face_roi: box, source_id: edit.sourceId} : box;
    }
    if (payload.facecam_roi) payload.layout = "facecam-gameplay";
    else if (payload.gameplay_roi) payload.layout = "gameplay-only";
    const revision = await post("/api/jobs/" + edit.id + "/clips/" + edit.clip.index + "/revise", payload);
    by("edit-dialog").close();
    announce("Rerender queued.", false, "result-note");
    const watch = setInterval(async () => {
      try {
        const job = await request("/api/jobs/" + revision.id);
        if (terminal.has(job.status)) {
          clearInterval(watch);
          if (job.status === "completed") await renderClips(edit.id);
          else announce(job.error?.message || "Rerender stopped.", true, "result-note");
        }
      } catch (error) { clearInterval(watch); announce(error.message, true, "result-note"); }
    }, 800);
  } catch (error) { announce(error.message, true, "edit-error"); }
  finally { by("revise").disabled = false; }
});

by("job-form").addEventListener("submit", submit);
by("inspect-button").addEventListener("click", inspectSource);
by("video-file").addEventListener("change", () => { by("video-name").textContent = by("video-file").files[0]?.name || "MP4, MOV, MKV, WebM or TS"; });
function describeCount() {
  const exact = input("count-mode") === "EXACT";
  by("yolox").disabled = !exact;
  const seconds = number("clip-count") * Math.max(number("duration-min"),number("campaign-min"));
  by("count-hint").textContent = exact ?
    "Includes lower-confidence cuts when needed. " + (by("overlap").checked ? "Overlap allowed." :
      "Needs at least " + Math.ceil(seconds) + " seconds of usable footage.") :
    "Returns fewer clips when the quality threshold or review budget limits selection.";
}
for (const id of ["clip-count","duration-min","campaign-min","count-mode","overlap"])
  by(id).addEventListener("input", describeCount);
describeCount();

function setMode(mode) {
  const exact = by("count-mode").querySelector('[value="EXACT"]');
  exact.disabled = mode === "live";
  if (mode === "live" && input("count-mode") === "EXACT") by("count-mode").value = "UP_TO";
  describeCount();
  document.querySelector("input[name=source-mode][value=" + mode + "]").checked = true;
  by("live-fields").hidden = mode !== "live";
  by("recording-fields").hidden = mode === "live";
  by("start-job").textContent = mode === "live" ? "Start capture" : "Start processing";
}
document.querySelectorAll("input[name=source-mode]").forEach(node => node.addEventListener("change", () => setMode(node.value)));
by("preset").addEventListener("change", () => {
  const p = state.presets[input("preset")];
  if (!p) return;
  const fields = {aspect:p.aspect,resolution:p.resolution,layout:p.layout || "shorts",
    "clip-count":p.clips,"count-mode":p.mode,"campaign-min":p.campaign_min_ms/1000,"campaign-max":p.campaign_max_ms/1000,
    "source-start":p.source_start_ms == null ? "" : p.source_start_ms/1000,
    "source-end":p.source_end_ms == null ? "" : p.source_end_ms/1000,
    instructions:p.instructions,hardware:p.hardware,audio:p.audio_profile,"audio-track":p.audio_stream,
    "reasoning-calls":p.reasoning_calls ?? "",
    "duration-min":p.min_ms/1000,"duration-max":p.max_ms/1000,"duration-pref":p.preferred_ms == null ? "" : p.preferred_ms/1000};
  for (const [id,value] of Object.entries(fields)) if (value !== undefined && !Number.isNaN(value)) by(id).value = value;
  if (p.allow_overlap !== undefined) by("overlap").checked = p.allow_overlap;
  if (p.use_yolox !== undefined) by("yolox").checked = p.use_yolox;
  describeCount();
  if (p.captions !== undefined) by("captions").checked = p.captions;
});
function loadPresets(presets) {
  state.presets = presets;
  const select = by("preset");
  select.replaceChildren(el("option", "Presets"));
  select.firstChild.value = "";
  for (const name of Object.keys(presets)) {
    const option = el("option", name[0].toUpperCase() + name.slice(1));
    option.value = name;
    select.append(option);
  }
}
by("save-preset").addEventListener("click", async () => {
  try {
    const data = await post("/api/presets", {name:input("preset-name"), requirements:requirements()});
    loadPresets(data.presets);
    by("preset").value = input("preset-name");
    announce("Preset saved.");
  } catch (error) { announce(error.message, true); }
});
by("refresh-jobs").addEventListener("click", () => jobs().catch(error => announce(error.message,true)));
by("cancel-job").addEventListener("click", async () => {
  try { await post("/api/jobs/" + state.job + "/cancel", {}); await refresh(); } catch (error) { announce(error.message,true); }
});
by("retry-job").addEventListener("click", async () => {
  try { const data = await post("/api/jobs/" + state.job + "/retry", {}); await selectJob(data.id); }
  catch (error) { announce(error.message,true); }
});
by("load-frame").addEventListener("click", loadFrame);
by("close-edit").addEventListener("click", () => by("edit-dialog").close());
request("/api/session").then(data => {
  state.token = data.token;
  const caps = data.capabilities || {};
  if (!caps.youtube) by("import-hint").textContent = "For YouTube links, run Setup-YouTube.cmd once and restart Studio. Only download permitted recordings.";
  else if (!caps.javascript) by("import-hint").textContent = "YouTube import needs a supported Deno or Node.js runtime.";
  by("model-status").textContent = [
    caps.language ? "MiniLM configured" : "MiniLM unavailable",
    caps.yolox ? "YOLOX found" : "YOLOX unavailable",
    caps.codex ? "Codex CLI found" : "Codex CLI unavailable"
  ].join(" · ");
  loadPresets(data.presets);
  const jobId = new URLSearchParams(location.search).get("job");
  if (/^[a-f0-9]{32}$/.test(jobId || "")) return selectJob(jobId);
  return jobs();
}).catch(error => announce(error.message,true));
setInterval(() => { if (state.job && state.rendered !== state.job) refresh().catch(error => announce(error.message,true)); }, 900);
