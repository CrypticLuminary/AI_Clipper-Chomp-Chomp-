"use strict";

let original = null, copyBudget = null;
const unsavedNotes = new Map();
const by = id => document.getElementById(id);
const input = id => by(id).value.trim();
const number = (id, fallback = null) => input(id) === "" ? fallback : Number(input(id));
const ms = id => number(id) === null ? null : Math.round(1000 * number(id));
const terminal = new Set(["completed", "partial", "failed", "cancelled"]);
const state = { token: "", presets: {}, job: null, rendered: null, edit: null, upload: new Map(), inspected: null };
const names = {resolving_source:"Resolving source", acquiring_media:"Acquiring media", processing_source:"Checking source",
  reading_transcript:"Reading transcript", running_story_editor:"Running story editor", local_editor_backend:"Local AI backend confirmed", local_editor_cpu_fallback:"GPU startup failed; using CPU",
  optimizing_boundaries:"Optimizing boundaries", preparing_review:"Preparing review"};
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
  if (!url) return announce("Enter a YouTube, Twitch or Google Drive link.", true);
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
    if (live && !original && !by("video-file").files.length) setMode("live");
    if (s.live_status === "completed" && !input("feed-url")) setMode("recording");
    area.replaceChildren(summary, el("p", live ? "Live broadcast. Attach a creator HLS feed to capture clips." :
      s.platform === "google_drive" ? "Studio can attempt a directly downloadable public Drive original. Restricted, folder, or confirmation-page links need an authorized local original. Do not change sharing permissions." :
      s.platform === "youtube" ? "Import a permitted recording directly or attach your original file." :
      "Attach a creator original to render clips. The share link provides source information and platform playback."));
    const actions = el("div", undefined, "inline");
    if (s.canonical_url) {
      const watch = link(s.platform === "google_drive" ? "Open in Google Drive" :
        "Watch on " + (s.platform === "youtube" ? "YouTube" : "Twitch"), s.canonical_url);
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
  } catch (error) {
    if (url === input("source-url")) area.replaceChildren(el("p", error.message, "error"));
  }
}

for (const key of ["classic","minimal","arcade","reaction","ice","neon","sport","amber","paper","bold"])
  by("caption-theme").add(new Option(pretty(key),key));
for (const key of ["surprise","success","fail","suspense","reveal","awkward","impact","playful","question","sparkle"])
  by("sound-cue").add(new Option(pretty(key),key));
by("section-minutes").addEventListener("change",()=>{
  by("section-options").hidden=!number("section-minutes");
  by("context-minutes").max=Math.min(10,number("section-minutes")/2 || 10);
});
function showCaptionSettings() {
  by("caption-options").hidden = !by("captions").checked;
  by("edit-caption-options").hidden = !by("edit-captions").checked;
  by("correct-captions").hidden = !by("edit-captions").checked || !state.edit?.clip.caption_lines?.length;
}
by("captions").checked = false;
for (const id of ["captions","edit-captions"]) by(id).addEventListener("change", showCaptionSettings);
function splitOptions() { by("split-options").hidden = input("layout") !== "facecam-gameplay"; }
by("layout").addEventListener("change",splitOptions);
function requirements() {
  const box = id => input("layout")==="facecam-gameplay" && input(id) ? input(id).split(",").map(Number) : null;
  return {dialogue_only:input("count-mode")==="STORY" && by("dialogue-only").checked, allow_overlap:by("overlap").checked, use_yolox:["EXACT","STORY"].includes(input("count-mode")) && by("yolox").checked, clips:number("clip-count"), mode:input("count-mode"), min_ms:ms("duration-min"), max_ms:ms("duration-max"),
    preferred_ms:ms("duration-pref"), campaign_min_ms:ms("campaign-min"), campaign_max_ms:ms("campaign-max"),
    aspect:input("aspect"), resolution:number("resolution"), layout:input("layout"), captions:by("captions").checked,
    caption_style:input("caption-theme"), caption_position:input("caption-position"), cue:input("sound-cue"),
    facecam_roi:box("cam-box"), gameplay_roi:box("screen-box"),
    audio_profile:input("audio"), audio_stream:number("audio-track", 0), hardware:input("hardware"),
    alternate_ctas:by("rotate-ctas").checked ? [...by("cta-options").options].map(o=>o.value).filter(t=>t!==input("closing-cta")).slice(0,9) : [],
    onscreen_title:by("onscreen-title").checked, closing_cta:input("closing-cta"),
    instructions:input("instructions"), reasoning_seconds:number("reasoning-seconds",600), reasoning_calls:number("reasoning-calls"),
    source_start_ms:ms("source-start"), source_end_ms:ms("source-end")};
}

function matchingCampaignSource(profile) {
  const rows = Array.isArray(profile?.sources) ? profile.sources : [];
  const matches = rows.filter(row => row?.url && row.url === input("source-url"));
  return matches.length === 1 ? matches[0] : null;
}
function selectedCampaignIntervals(row) {
  const start = ms("source-start") ?? 0, end = ms("source-end");
  return (row?.intervals || []).filter(span => start >= span.start_ms &&
    (span.end_ms === null || end !== null && end <= span.end_ms) &&
    (end === null || end > start));
}
function syncCampaignSources() {
  let profile;
  try { profile = JSON.parse(input("campaign-profile")); } catch {}
  const rows = Array.isArray(profile?.sources) ? profile.sources : [];
  const select = by("campaign-source");
  select.replaceChildren(new Option("Choose a listed recording",""));
  for (const row of rows) if (row?.url)
    select.add(new Option(row.url,row.url));
  const selected = matchingCampaignSource(profile);
  select.value = selected?.url || "";
  by("campaign-source-picker").hidden = !rows.length;
  by("source-confirmation-row").hidden = !rows.length;
  by("source-confirmed").disabled = !selected;
  if (!selected) by("source-confirmed").checked = false;
  by("campaign-source-note").textContent = selected ?
    "Selected recording only. Review its rights and time range before confirming." :
    "Select one recording from the brief. Each source requires its own rights confirmation.";
}
by("campaign-source").addEventListener("change", () => {
  const url = input("campaign-source");
  let profile;
  try { profile = JSON.parse(input("campaign-profile")); } catch { return; }
  const selected = (profile?.sources || []).find(row => row?.url && row.url === url);
  if (!selected || url === input("source-url")) { syncCampaignSources(); return; }
  applySetting("source-url",url);
  const interval = selected.intervals?.length === 1 ? selected.intervals[0] : null;
  applySetting("source-start",interval ? interval.start_ms/1000 : "");
  applySetting("source-end",interval?.end_ms != null ? interval.end_ms/1000 : "");
  resetSourceReview();
  clearSourceInspection();
  syncCampaignSources();
});
function campaignProfile() {
  const profile = JSON.parse(input("campaign-profile"));
  const row = matchingCampaignSource(profile);
  if (by("source-confirmed").checked && row) {
    if (row.rights_state === "unknown") row.rights_state = "confirmed";
    const matches = selectedCampaignIntervals(row);
    // A confirmation is scoped to this exact source and one selected interval.
    if (matches.length === 1 && matches[0].boundary_state === "unknown")
      matches[0].boundary_state = "confirmed";
  }
  return profile;
}
by("save-profile").onclick = () => {
  try {
    const file = new Blob([JSON.stringify(campaignProfile(),null,2)], {type:"application/json"});
    const link = document.createElement("a");
    link.download = "campaign-profile.json";
    link.href = URL.createObjectURL(file);
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),3000);
  } catch { announce("Load a valid campaign profile first.",true); }
};
let campaignVersion = 0, campaignTimer, campaignBusy = false, campaignFailed = false;
let appliedFields = [];
const customStyle = new Set();
for (const id of ["resolution","layout","caption-theme"]) {
  by(id).addEventListener("change",()=>customStyle.add(id));
}
function resetCampaign() {
  clearTimeout(campaignTimer);
  campaignVersion++;
  campaignBusy = campaignFailed = false;
  const sourceBefore = [input("source-url"),input("source-start"),input("source-end")].join("\n");
  for (const {node,prop,prior,value,custom} of [...appliedFields].reverse())
    if (node[prop] === value && !(custom && customStyle.has(custom))) node[prop] = prior;
  if (sourceBefore !== [input("source-url"),input("source-start"),input("source-end")].join("\n")) {
    resetSourceReview();
    clearSourceInspection();
  }
  appliedFields = [];
  by("campaign-profile").value = "";
  by("campaign-reviewed").checked = by("source-confirmed").checked = false;
  by("campaign-results").hidden = true;
  by("campaign-confirmations").hidden = true;
  syncCampaignSources();
  by("cta-options").replaceChildren();
  by("rotate-row").hidden = true;
  by("rotate-ctas").checked = false;
  showCaptionSettings();
  splitOptions();
  describeCount();
}
function applySetting(id,value,prop="value") {
  const node = by(id), prior = node[prop];
  node[prop] = value;
  appliedFields.push({node,prop,prior,value:node[prop]});
  if (["source-url","source-start","source-end"].includes(id) && prior !== node[prop]) {
    resetSourceReview();
    if (id === "source-url") clearSourceInspection();
  }
}
async function importCampaign(payload) {
  resetCampaign();
  campaignBusy = true;
  const version = campaignVersion;
  const area = by("campaign-results");
  area.hidden = false;
  area.replaceChildren(el("p", "Reading campaign requirements."));
  try {
    const result = await post(payload.documents ? "/api/campaign-documents" : "/api/campaign-import", payload);
    if (version !== campaignVersion) return;
    by("campaign-brief").value = result.brief;
    by("campaign-profile").value = JSON.stringify(result.profile,null,2);
    by("campaign-reviewed").checked=false; by("source-confirmed").checked=false;
    area.replaceChildren(el("strong", "Campaign settings applied"));
    const meta = result.profile.campaign;
    if (result.selected_format) area.append(el("p","Priority format · "+result.selected_format, "format-label"));
    if (result.creator_first) area.append(el("p","Creator name first. Verify the name card on each video."));
    if (result.creators?.length) {
      const roster = el("details");
      roster.append(el("summary", result.creators.length + " cast entries to check against on-screen names"));
      for (const entry of result.creators) roster.append(el("p",entry));
      area.append(roster);
    }
    for (const text of result.cta_options || []) {
      const option = el("option",text);
      option.value = text;
      by("cta-options").append(option);
    }
    if (result.cta_options?.length>1) {
      by("rotate-row").hidden = false;
      by("rotate-ctas").checked = true;
      area.append(el("p","Closing lines · "+result.cta_options.join(" / ")));
    }
    if (result.guidance) {
      const merged = [input("instructions"),result.guidance].filter(Boolean).join("\n");
      if (merged.length <= 4000) {
        applySetting("instructions",merged);
        area.append(el("p","Moment preferences · "+result.guidance));
      } else area.append(el("p","Not enough space in moment preferences for "+result.guidance, "warning"));
    }
    area.append(el("p",(result.documents?.join(", ") || meta.provider || "Pasted brief")+" · "+new Date(meta.retrieved_at).toLocaleString()));
    if (result.source_url) area.append(el("p",meta.canonical_url));
    for (const setting of result.settings) {
      if (setting.field === "title") applySetting("onscreen-title",setting.value,"checked");
      else if (setting.field === "cta") {
        if (!setting.value) applySetting("closing-cta","");
        else if (!input("closing-cta") && result.cta_options?.length) applySetting("closing-cta",result.cta_options[0]);
        area.append(el("p","Check the closing text. Choose another approved line for consecutive posts.","warning"));
      } else if (setting.field === "source") applySetting("source-url",result.profile.sources?.[0]?.url || setting.value);
      else if (setting.field === "range") {
        applySetting("source-start",setting.value[0]/1000);
        applySetting("source-end",setting.value[1] === null ? "" : setting.value[1]/1000);
      } else if (setting.field === "duration") {
        for (const prefix of ["duration","campaign"]) {
          applySetting(prefix+"-min",setting.value[0]);
          applySetting(prefix+"-max",setting.value[1]);
        }
        applySetting("duration-pref","");
      } else if (setting.field === "captions") {
        applySetting("captions",setting.value,"checked");
        if (setting.value && !by("transcript-file").files.length) applySetting("transcribe",true,"checked");
      } else if (setting.field === "count") applySetting("clip-count",setting.value);
      else if (setting.field === "effects") applySetting("sound-cue","off");
      else if (setting.field === "position") applySetting("caption-position",setting.value);
      else if (["resolution","layout","audio","aspect"].includes(setting.field)) applySetting(setting.field,setting.value);
      splitOptions();
      area.append(el("p", pretty(setting.field) + " · " + setting.value + " — " + setting.evidence + (setting.locator ? " ("+setting.locator+")" : "")));
    }
    showCaptionSettings();
    const recommended=[];
    const styleFields={
      resolution:["resolution", "1080 px short edge"],
      layout:["layout", "fit the whole scene"],
      caption_style:["caption-theme","minimal captions"]
    };
    for (const [key,value] of Object.entries(result.studio_defaults || {})) {
      if (!Object.hasOwn(styleFields,key) || input("preset")) continue;
      const [id,label]=styleFields[key];
      if (customStyle.has(id) || (key==="caption_style" && !by("captions").checked)) continue;
      if (![...by(id).options].some(o=>o.value===String(value))) continue;
      applySetting(id,value);
      appliedFields[appliedFields.length-1].custom=id;
      recommended.push(label);
    }
    if (recommended.length) {
      splitOptions();
      area.append(el("p","Studio defaults for episode clips · "+recommended.join(", ")+". You can change these below.","format-label"));
    }
    if (!result.settings.length) area.append(el("p", "No supported settings were recognized. Configure them manually."));
    if (result.conflicts.length) area.append(el("p", "Conflicting values need review: " + result.conflicts.join(", "), "warning"));
    const missing = ["source","duration","aspect","captions","layout"].filter(k=>!result.settings.some(s=>s.field===k || k==="source" && s.field==="sources"));
    if (missing.length) area.append(el("p","Check manually · "+missing.join(", ")));
    if (result.review?.length) {
      const review = el("details");
      review.append(el("summary","Review remaining requirements ("+result.review.length+")"));
      for (const note of result.review) review.append(el("p",note));
      area.append(review);
    }
    area.append(el("p", result.notice, "warning"));
    by("campaign-profile").closest("details").open=false;
    by("campaign-confirmations").hidden=false;
    syncCampaignSources();
    describeCount();
  } catch (error) {
    if (version !== campaignVersion) return;
    campaignFailed = true;
    by("campaign-brief").closest("details").open = true;
    area.replaceChildren(el("p", error.message + " Paste the brief and choose Read brief, or detach the campaign.", "error"));
  } finally {
    if (version === campaignVersion) campaignBusy = false;
  }
}
by("campaign-url").addEventListener("input",()=>{
  resetCampaign();
  by("campaign-brief").value = "";
  const url = input("campaign-url");
  if (!url) return;
  campaignBusy = true;
  campaignTimer = setTimeout(()=>importCampaign({url}),550);
});
by("campaign-brief").addEventListener("input",()=>{
  resetCampaign();
  campaignFailed = !!(input("campaign-brief") || input("campaign-url"));
});
by("campaign-profile").addEventListener("input",()=>{
  by("campaign-reviewed").checked=false;
  resetSourceReview();
  clearTimeout(campaignTimer);
  campaignVersion++;
  campaignBusy = false;
  by("campaign-confirmations").hidden=!input("campaign-profile");
  syncCampaignSources();
  campaignFailed = !input("campaign-profile") && !!input("campaign-url");
});
by("detach-campaign").onclick = () => {
  resetCampaign();
  by("campaign-files").value = by("campaign-url").value = by("campaign-brief").value = "";
};

by("campaign-import").addEventListener("click", () => importCampaign({url:input("campaign-url")}));
by("campaign-extract").addEventListener("click", () => importCampaign({brief:input("campaign-brief")}));
by("campaign-read-files").addEventListener("click", readCampaignFiles);
by("campaign-files").addEventListener("change", readCampaignFiles);
async function readCampaignFiles() {
  resetCampaign();
  by("campaign-url").value = by("campaign-brief").value = "";
  campaignBusy = true;
  const version = campaignVersion;
  try {
    const files = [...by("campaign-files").files];
    if (!files.length || files.length > 10 || files.reduce((n,f) => n+f.size,0) > 10*1024*1024)
      throw new Error("Choose 1 to 10 documents, up to 10 MiB total.");
    const documents = await Promise.all(files.map(file => new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve({name:file.name,data:String(reader.result).split(",",2)[1]});
      reader.onerror = () => reject(new Error("Could not read " + file.name));
      reader.readAsDataURL(file);
    })));
    if (campaignVersion === version) await importCampaign({documents});
  } catch (error) {
    if (campaignVersion !== version) return;
    campaignBusy = false;
    campaignFailed = true;
    announce(error.message,true);
  }
}

async function submit(event) {
  event.preventDefault();
  const start = by("start-job");
  if (start.disabled) return;
  start.disabled = true;
  const kind = document.querySelector("input[name=source-mode]:checked").value;
  try {
    if (kind === "live" && !input("feed-url")) {
      throw new Error("Add a creator-authorized HLS playlist. Use Monitor live status for a platform URL without a feed.");
    }
    let youtube = false;
    if (by("choose-original").disabled) throw new Error("Finish selecting the original first.");
    const selected = kind === "recording" ? original : null;
    if (kind === "recording" && input("source-url") && !selected && !by("video-file").files.length &&
        !input("media-url") && !by("twitch-download").checked) {
      const host = new URL(input("source-url")).hostname.toLowerCase();
      youtube = /^(?:(?:www|m)\.)?(?:youtube\.com|youtu\.be)$/.test(host);
      if (/^(?:(?:www|m)\.)?twitch\.tv$/.test(host) || host === "clips.twitch.tv")
        throw new Error("Attach the creator's original recording or an authorized HTTPS file to render this source.");
    }
    if (campaignBusy) throw new Error("Wait for campaign settings to finish loading.");
    if (campaignFailed) throw new Error("Read the campaign brief or detach the campaign before starting.");
    const campaign = input("campaign-profile") ? campaignProfile() : null;
    if (campaign && !by("campaign-reviewed").checked) {
      by("campaign-reviewed").focus();
      throw new Error("Review the campaign settings and confirm permission for AI editing.");
    }
    const extra = kind==="recording" ? input("more-links").split(/\s+/).filter(Boolean) : [];
    if (campaign?.sources?.length) {
      const selected = matchingCampaignSource(campaign);
      if (!selected || selected.rights_state !== "confirmed")
        throw new Error("Choose one listed campaign recording and confirm its individual rights.");
      if (selected.intervals?.length && !selectedCampaignIntervals(selected).some(span=>span.boundary_state==="confirmed"))
        throw new Error("Select and confirm a time range within one authorized interval.");
      if (extra.length) throw new Error("Submit each rights-confirmed campaign recording independently.");
    }
    if (extra.length && (!youtube || by("transcript-file").files.length))
      throw new Error("Use a YouTube URL above and automatic transcription for a multi-link queue.");
    const links = [...new Set([input("source-url"),...extra])];
    const files = kind === "recording" ? [...by("video-file").files] : [];
    if (links.length>500 || files.length>500) throw new Error("Queue up to 500 recordings at once.");
    if (selected && (files.length || input("media-url") || by("twitch-download").checked))
      throw new Error("Clear the extra media source before using the original.");
    if (files.length>1 && (input("source-url") || input("media-url") || by("transcript-file").files.length))
      throw new Error("Clear the source URL, media URL and shared transcript to queue multiple local files.");
    const control = requirements();
    const local = control.mode === "STORY" && input("story-provider") !== "codex";
    const modelName = local ? null : input("provider-model") || null;
    if (control.mode === "STORY" && !local && !modelName)
      throw new Error("Enter a Codex model or select the local vision model for story review.");
    if (modelName && !by("provider-confirmed").checked)
      throw new Error("Confirm the Codex evidence request before uploading.");
    by("choose-original").disabled=true;
    await post("/api/requirements", control);
    announce(kind === "recording" ? "Preparing the recording…" : "Starting live capture…");
    const transcript = kind === "recording" ? await upload(by("transcript-file").files[0]) : null;
    const spec = {kind, campaign, priority:input("priority"),
      media_url:kind === "recording" ? input("media-url") || null : null, transcript_upload:transcript,
      feed_url:kind === "live" ? input("feed-url") || null : null, live_seconds:number("live-seconds", 300),
      rights_ref:input("rights-ref"), confirmed:by("permission").checked,
      asr_device:input("asr-device"), provider_model:modelName, local_director:local,
      local_model:local && input("story-provider") !== "local" ? input("story-provider") : null,
      provider_confirmed:by("provider-confirmed").checked, requirements:control,
      section_minutes:youtube ? number("section-minutes",0) : 0,
      context_minutes:number("context-minutes",0), keep_sections:by("keep-sections").checked,
      youtube_download:youtube, youtube_quality:input("youtube-quality"), transcribe:kind === "live" || by("transcribe").checked,
      twitch_download:kind === "recording" && by("twitch-download").checked};
    const submitted = [];
    if (links.length > 1) {
      const result = await post("/api/batch", {...spec,sources:links});
      submitted.push(...result.jobs.map(j=>j.id));
    } else {
      for (const file of files.length ? files : [null]) {
        try {
          const result = await post("/api/jobs", {...spec,source:links[0] || null,upload:await upload(file),
            ...(selected ? {original_key:selected.key} : file ? {recording_name:file.name} : {})});
          submitted.push(result.id);
          announce(submitted.length + " queued");
        } catch(e) {
          throw new Error(submitted.length+" already queued. "+(file?.name || "Source")+" — "+e.message);
        }
      }
    }
    announce(submitted.length+" job(s) submitted.");
    await selectJob(submitted[0]);
    by("activity").scrollIntoView({behavior:"smooth",block:"start"});
  } catch (error) { announce(error.message, true); }
  finally { start.disabled = false; by("choose-original").disabled=false; }
}

let jobRows = [], jobLimit = 50;
async function jobs() {
  jobRows = (await request("/api/jobs")).jobs;
  renderJobs();
}
by("find-job").oninput = () => { jobLimit = 50; renderJobs(); };
by("older-jobs").onclick = () => { jobLimit += 50; renderJobs(); };
function renderJobs() {
  const q = input("find-job").toLowerCase();
  const visible = jobRows.filter(j=>j.kind !== "revision" && [j.label,j.status,j.id,Number.isInteger(j.produced)?j.produced+" clips":""].join(" ").toLowerCase().includes(q));
  by("history-empty").hidden=!!visible.length;
  by("history-empty").textContent = q ? "No matches. Try the recording name or clear the search." : "Your first recording will appear here.";
  by("older-jobs").hidden = visible.length <= jobLimit;
  by("jobs").replaceChildren(...visible.slice(0,jobLimit).map(j => {
    const node = button(j.label, async () => {
      await selectJob(j.id);
      if (state.job===j.id && ["completed","partial"].includes(j.status))
        by("results").scrollIntoView({block:"start"});
    });
    const date = new Date(j.created_at);
    const when = Number.isNaN(date.valueOf()) ? "" : date.toLocaleString(undefined,
      {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});
    const count = Number.isInteger(j.produced) ? j.produced+(j.produced===1?" clip":" clips") : "";
    node.append(el("small", [pretty(j.status),count,when,j.id.slice(0,8)].filter(Boolean).join(" · ")));
    node.setAttribute("aria-current", String(j.id === state.job));
    return node;
  }));
}

async function selectJob(id) {
  state.job = id;
  history.replaceState(null, "", "?job=" + id + location.hash);
  state.rendered = null;
  for (const video of by("clip-list").querySelectorAll("video")) video.pause();
  by("clip-list").replaceChildren();
  by("video-review").hidden = true;
  by("video-review").replaceChildren();
  by("download-all").hidden = true;
  by("download-approved").hidden = true;
  by("result-tools").hidden = true;
  by("result-metrics").hidden = true;
  by("results-empty").hidden = false;
  by("progress-panel").hidden = true;
  by("decision-count").hidden = true;
  by("results-heading").textContent="Results";
  by("clip-filter").value = "all";
  by("result-note").textContent = "Clips will appear here after rendering.";
  await refresh();
  if (state.rendered !== id) await jobs();
}

async function refresh() {
  if (!state.job) return;
  const id = state.job;
  const data = await request("/api/jobs/" + id);
  if (id !== state.job) return;
  const details = data.progress || {};
  const errorText = typeof data.error === "string" ? data.error : data.error?.message;
  let message = errorText || [
    details.sections ? "Section " + details.section + " of " + details.sections : null,
    details.model ? "Qwen " + details.model.toUpperCase() : null,
    details.backend === "cuda" ? (Number.isInteger(details.gpu_layers) && Number.isInteger(details.total_layers)
      ? "CUDA: " + details.gpu_layers + "/" + details.total_layers + " layers verified" : "CUDA requested") :
      details.backend === "cpu" ? "CPU backend" : null,
    details.transcript_total_ms ? sourceClock(details.transcript_completed_ms) + " of " +
      sourceClock(details.transcript_total_ms) + " transcribed" : null,
    details.current_clip ? "Rendering " + details.current_clip + " of " + details.selected : null,
    details.source_ms !== undefined ? "Scanned " + Math.floor(details.source_ms/60000) + " min" : null,
    details.scenes_total ? "Timeline scene " + details.scene_number + " of " + details.scenes_total : null,
    details.scenes_reviewed !== undefined ? details.scenes_reviewed + " of " + details.scenes_total + " scenes reviewed" : null,
    details.candidates !== undefined ? details.candidates + " candidates" : null,
    !details.scenes_total && details.investigated !== undefined ? details.investigated + " investigated" : null,
    details.ingested_chunks !== undefined ? details.ingested_chunks + " chunks" : null,
    details.live_status ? "Stream " + pretty(details.live_status).toLowerCase() : null,
    data.kind === "monitor" ? "Metadata only" : null,
    details.bytes_received ? (details.bytes_received / (1024*1024)).toFixed(1) + " MiB received" : null,
    (details.produced ?? data.produced) !== undefined ? (details.produced ?? data.produced) + " clips produced" : null,
  ].filter(Boolean).join(" · ");
  if (!message) message = data.label;
  const label=jobRows.find(j=>j.id===id)?.label || data.label;
  by("results-heading").textContent=label ? "Results · "+label : "Results";
  const status = by("status");
  const stage = pretty(data.stage);
  if (status.children[0]?.textContent !== stage || status.children[1]?.textContent !== message) {
    const timer = el("p");
    timer.setAttribute("role", "timer");
    timer.setAttribute("aria-live", "off");
    status.replaceChildren(el("strong", stage), el("p", message, data.error ? "error" : ""), timer);
  }
  const finished = terminal.has(data.status);
  // Only directly measured progress for the current stage, never an overall ETA.
  const pairs = [[details.transcript_completed_ms,details.transcript_total_ms],
    [details.scenes_reviewed,details.scenes_total]];
  const measured = !finished && pairs.find(([n,d])=>Number.isFinite(n) && Number.isFinite(d) && d>0 && n>=0 && n<=d);
  by("progress-panel").hidden = !measured;
  if (measured) {
    by("stage-progress").max=measured[1];
    by("stage-progress").value=measured[0];
  }
  const startedAt = Date.parse(data.created_at);
  const stageAt = Date.parse(data.stage_started_at);
  const endAt = finished ? (Number.isFinite(stageAt) ? stageAt : Date.parse(data.updated_at)) : Date.now();
  const timer = status.children[2];
  if (timer && Number.isFinite(startedAt) && Number.isFinite(endAt)) {
    const elapsed = sourceClock(Math.max(0, endAt - startedAt));
    const stageTime = !finished && Number.isFinite(stageAt) && stageAt > startedAt
      ? " · " + sourceClock(Math.max(0, endAt - stageAt)) + " in this stage" : "";
    const timing = elapsed + " elapsed" + stageTime;
    if (timer.textContent !== timing) timer.textContent = timing;
  } else if (timer) {
    timer.textContent = "";
  }
  by("cancel-job").hidden = terminal.has(data.status);
  by("retry-job").hidden = !terminal.has(data.status);
  by("events").replaceChildren(...data.events.slice(-8).map(event => el("li", pretty(event.stage))));
  if (terminal.has(data.status) && state.rendered !== id) {
    if (data.kind === "monitor" && data.status === "completed")
      announce(data.monitor_summary, false, "result-note");
    else if (data.status === "completed" || data.status === "partial") await renderClips(id);
    else announce(errorText || "This job has no completed exports.", Boolean(data.error), "result-note");
    if (state.job===id) {
      state.rendered = id;
      await jobs();
    }
  }
}

function sourceClock(ms) {
  const seconds = Math.floor(ms/1000);
  return [Math.floor(seconds/3600), Math.floor(seconds/60)%60, seconds%60]
    .map(x => String(x).padStart(2,"0")).join(":");
}

function showVideoChecks(job, items, count, reveal) {
  const panel = by("video-review");
  panel.replaceChildren();
  panel.hidden = !items.length || !items.some(c => c.video_review);
  if (panel.hidden) return;
  const head = el("div",undefined,"audit-head");
  const heading = el("div");
  heading.append(el("h3","Video checks"));
  const sampled = items.filter(c => c.overlay_check).length;
  const summary = el("p",sampled + " of " + items.length + " checked for visible text","hint");
  summary.setAttribute("role","status");
  heading.append(summary);
  head.append(heading);
  const pending = items.filter(c => c.has_video && !c.overlay_check && (c.onscreen_title || c.closing_cta));
  if (pending.length) {
    const inspect = button("Check rendered text", async () => {
      let unavailable = 0;
      for (const [i,c] of pending.entries()) {
        if (job!==state.job || !head.isConnected) return;
        summary.textContent = "Reading opening and closing frames · " + (i+1) + " / " + pending.length;
        const result = await post("/api/jobs/"+job+"/clips/"+c.index+"/inspect",{});
        if (result.state==="unavailable") unavailable++;
      }
      if (state.job!==job) return;
      await renderClips(job);
      if (unavailable) panel.prepend(el("p","Text recognition unavailable on "+unavailable+" exports. Check the frames manually.","warning"));
    });
    head.append(inspect);
  }
  const wrap=el("div",undefined,"audit-wrap");
  wrap.tabIndex=0;
  wrap.setAttribute("aria-label","Video checks by clip");
  const table=el("table",undefined,"audit-table");
  const titles=table.createTHead().insertRow();
  for (const name of ["Clip / source","Picture & audio","Title / CTA","Captions","Review"]) {
    const th=el("th",name);
    th.scope="col"; titles.append(th);
  }
  const body=table.createTBody();
  for (const c of items) {
    const row=body.insertRow();
    const info=c.video_review || {checks:{},notes:[]};
    const ch=info.checks;
    const first=el("th");
    first.scope="row";
    const open = button(String(c.index).padStart(2,"0")+"  "+(c.onscreen_title || c.title || "Untitled"),()=>reveal(c,0));
    open.className="audit-link";
    first.append(open,el("small",sourceClock(c.start_ms)+" · "+((c.end_ms-c.start_ms)/1000).toFixed(1)+" s"));
    row.append(first);
    const format=row.insertCell();
    format.append(el("span",c.width && c.height ? c.width+"×"+c.height : "No render",ch.frame==="match"?"":"flag"));
    format.append(el("small",Number.isFinite(c.audio_mean_dbfs) ? c.audio_mean_dbfs.toFixed(1)+" dBFS" : "Check audio",ch.audio==="quiet"?"flag":""));
    const overlays=row.insertCell();
    for (const key of ["title","cta"]) {
      const sample=c.overlay_check?.[key];
      const part=key==="title"?"Title":"CTA";
      const jump = button(part+" · "+(ch[key] || "review"),()=>reveal(c,sample?.at_ms ??
          (key==="title"?Math.min(800,(c.end_ms-c.start_ms)/3):Math.max(0,c.end_ms-c.start_ms-1000))));
      jump.className="audit-seek "+(ch[key]==="seen"?"seen":ch[key]==="off"?"muted":"flag");
      jump.title=c[key==="title"?"onscreen_title":"closing_cta"] || part;
      overlays.append(jump);
    }
    const captions=row.insertCell();
    captions.append(el("span",pretty(ch.captions || "review"),["on","off"].includes(ch.captions)?"":"flag"));
    const timing=info.timing;
    if (timing?.flagged) {
      const cue=button(timing.flagged+" of "+timing.count+" fast",()=>reveal(c,timing.at_ms));
      cue.className="audit-seek flag";
      cue.title="Jump to the hardest cue to read · "+timing.characters_per_second+" characters/s";
      captions.append(cue);
    }
    const last=row.insertCell();
    const actions=info.notes.slice();
    if (ch.creator==="verify name") actions.push("Verify name");
    if (ch.audio==="quiet") actions.push("Quiet audio");
    if (ch.frame==="mismatch") actions.push("Aspect ratio");
    if (c.cast_card) last.append(el("small",c.cast_card.name));
    if (actions.length) last.append(el("span",actions.join(" · "),"flag"));
    const review=button(c.feedback?.decision==="uncertain" ? "Revisit" : c.feedback ? pretty(c.feedback.decision) : "Open clip",()=>reveal(c,0));
    review.className="audit-seek";
    last.append(review);
  }
  wrap.append(table);
  panel.append(head,wrap,el("p","Select a title or CTA to see its frame. Seen means the words matched in a sampled frame. Check the story, names and readability before approval.","hint"));
}

async function renderClips(id) {
  const data = await request("/api/jobs/" + id + "/clips");
  if (state.job !== id) return;
  by("download-all").hidden = !data.clips.some(c => c.has_video);
  by("download-all").href = "/api/jobs/" + id + "/zip";
  // Current rows may include diagnostics or revised previews. The original run
  // count describes the manifest at creation, not the current revision list.
  const ready = data.clips.filter(c => c.has_video && c.visual_disposition !== "NEEDS_FRAMING");
  const diagnostics = data.clips.filter(c => c.visual_disposition === "NEEDS_FRAMING").length;
  const noPreview = data.clips.filter(c => !c.has_video && c.visual_disposition !== "NEEDS_FRAMING").length;
  const recordedDiagnostics = data.count_result?.framing_diagnostics;
  const approved=ready.filter(c=>c.feedback?.decision==="approve").length;
  by("result-metrics").hidden=false;
  by("metric-ready").textContent=String(ready.length);
  by("metric-approved").textContent=String(approved);
  by("metric-diagnostic").textContent=String(diagnostics);
  by("metric-missing").textContent=String(noPreview);
  by("results-empty").hidden=true;
  by("download-approved").hidden=!approved;
  by("download-approved").textContent="Approved only ("+approved+")";
  by("download-approved").href="/api/jobs/"+id+"/approved-zip";
  const shortfallLabel = Number.isInteger(data.count_result?.produced) && data.count_result.produced !== ready.length
    ? "Original run: Shortfall " : "Shortfall ";
  const suffix = data.count_result?.shortfall ? " · " + shortfallLabel + data.count_result.shortfall + ". " + data.count_result.explanation : "";
  const label = data.count_result?.mode === "EXACT" ? " exact-count drafts ready for review" :
    data.count_result?.mode === "STORY" ? " story candidates ready for review" : " clips ready for review";
  const notes = [];
  const campaignRows = ready.filter(c=>c.campaign_readiness);
  if (campaignRows.length) {
    const blocked = campaignRows.filter(c=>c.campaign_readiness.state==="blocked").length;
    notes.push(blocked + " of " + campaignRows.length + " reviewable drafts blocked by campaign title or creator requirements. Campaign drafts still need manual compliance review.");
  }
  if (diagnostics) notes.push(diagnostics + " framing diagnostic" + (diagnostics === 1 ? "" : "s") + " in this list.");
  if (noPreview) notes.push(noPreview + " clip" + (noPreview === 1 ? "" : "s") + " without a preview.");
  if (recordedDiagnostics > 0 && recordedDiagnostics !== diagnostics)
    notes.push("Original run recorded " + recordedDiagnostics + " framing diagnostic" + (recordedDiagnostics === 1 ? "" : "s") + ".");
  const headline = data.clips.length ? ready.length + label + "." : "No candidates met the requirements.";
  announce([headline + suffix, ...notes].join(" "), false, "result-note");
  if (data.count_result?.editor_model) {
    const c = data.count_result;
    if (c.editor_model) by("result-note").append(" Qwen "+c.editor_model.toUpperCase()+"."+(c.switches?.length ? " "+c.switches.join(". ")+".":""));
  }
  if (data.count_result?.scenes_total) {
    const c = data.count_result;
    by("result-note").append(" Reviewed " + c.scenes_seen + " of " + c.scenes_total + " scenes in " + c.model_calls + " model calls.");
  }
  if (data.count_result?.reused_calls) by("result-note").append(" Reused " + data.count_result.reused_calls + " identical dialogue decisions.");
  if (data.count_result?.reserve_cuts) by("result-note").append(" Includes " + data.count_result.reserve_cuts + " fallback cuts.");
  if (data.analysis_warnings?.length) by("result-note").append(" " + data.analysis_warnings.join(" "));
  by("result-tools").hidden = !data.clips.length;
  const draw = () => {
    const filter = input("clip-filter");
    const items = data.clips.filter(c => {
      if (filter==="pending") return !c.feedback;
      if (filter==="diagnostic") return c.visual_disposition==="NEEDS_FRAMING";
      if (filter==="missing") return !c.has_video && c.visual_disposition!=="NEEDS_FRAMING";
      if (filter==="timing") return c.video_review?.checks?.captions==="check timing";
      if (filter==="creator") return c.video_review?.checks?.creator==="verify name";
      if (["approve","reject","uncertain"].includes(filter)) return c.feedback?.decision===filter;
      const model = ["batch_story","batch_director","batch_minilm","batch_yolox","evolution_director_verified"].includes(c.ranking_method);
      return filter === "all" || (filter === "model") === model;
    });
    if (input("clip-sort") === "time") items.sort((a,b) => a.start_ms-b.start_ms);
    const stats = by("decision-count");
    stats.hidden=!data.clips.length;
    const total = value=>data.clips.filter(c=>c.feedback?.decision===value).length;
    stats.textContent = items.length+" of "+data.clips.length+" shown · "+total(undefined)+" awaiting decision · "+
      total("uncertain")+" to revisit · "+total("approve")+" approved · "+total("reject")+" rejected. Decisions stay local.";
    const list = by("clip-list");
    for (const video of list.querySelectorAll("video")) video.pause();
    list.replaceChildren();
    let offset = 0;
    const more = button("Show more clips", () => nextPage());
    const nextPage = () => {
      more.remove();
      for (const clip of items.slice(offset,offset+20)) list.append(clipCard(id,clip));
      offset += 20;
      if (offset < items.length) {
        more.textContent = "Show more clips (" + (items.length-offset) + " remaining)";
        list.append(more);
      }
    };
    nextPage();
    showVideoChecks(id, items, data.count_result, (clip, at) => {
      const position = items.indexOf(clip);
      while (position >= offset) nextPage();
      const target = list.children[position];
      target.scrollIntoView({block:"start",behavior:"smooth"});
      const player = target.querySelector("video");
      if (player) {
        for (const other of list.querySelectorAll("video")) other.pause();
        player.focus({preventScroll:true});
        seekClip(player,at);
      }
    });
    if (!items.length && data.clips.length) by("clip-list").append(el("p","No clips match this filter."));
  };
  by("clip-sort").onchange = by("clip-filter").onchange = draw;
  draw();
}

function seekClip(video, at) {
  video.pause();
  if (video.readyState === 0) {
    video.preload="auto";
    video.onloadedmetadata=()=>{ video.onloadedmetadata=null; video.currentTime=at/1000; };
    if (video.networkState===0 || video.networkState===1) video.load();
  } else video.currentTime=at/1000;
}

function clipCard(id, clip) {
  const card = el("article", undefined, "clip-card" +
    (clip.visual_disposition==="NEEDS_FRAMING" ? " diagnostic" : !clip.has_video ? " missing-preview" : ""));
  const root = "/api/jobs/" + id + "/clips/" + clip.index + "/";
  if (clip.has_video) {
    const video = el("video");
    video.controls = true;
    video.addEventListener("play",()=>{
      for (const v of by("clip-list").querySelectorAll("video")) if (v!==video) v.pause();
    });
    video.addEventListener("error",()=>{
      announce("Clip "+clip.index+" could not play. Refresh the job or check that the render still exists.",true,"result-note");
    });
    video.preload = "none";
    video.playsInline = true;
    video.src = root + "play" + (clip.revision ? "?revision=" + clip.revision : "");
    video.setAttribute("aria-label", clip.title || "Clip " + clip.index);
    card.append(video);
  }
  const text = el("div");
  text.append(el("h3", String(clip.index).padStart(2,"0")+"  "+(clip.onscreen_title || clip.title || "Untitled")));
  text.append(el("p", sourceClock(clip.start_ms) + "–" + sourceClock(clip.end_ms) + " · " +
    sec(clip.media_duration_ms ?? clip.end_ms - clip.start_ms) + " s" +
    (clip.width && clip.height ? " · " + clip.width + "×" + clip.height : ""), "clip-timing"));
  const label = clip.visual_disposition === "NEEDS_FRAMING" ? "Framing diagnostic · reframe the clip" :
    !clip.has_video ? "No preview available" :
    clip.revision ? "Revised clip · review again" :
    clip.ranking_method === "batch_story" && clip.dialogue_only ? "Dialogue review · check visuals" :
    clip.ranking_method === "batch_story" ? "Story reviewed in two passes" :
    clip.ranking_method === "batch_director" ? "Codex story selection" :
    clip.ranking_method === "batch_minilm" ? "MiniLM dialogue selection" :
    clip.ranking_method === "batch_dialogue" ? "Dialogue timing" :
    clip.ranking_method === "batch_yolox" ? "YOLOX subject interruption" :
    clip.ranking_method === "batch_signal" ? "Activity cue · check the story" :
    clip.ranking_method === "batch_reserve" ? "Count fallback · check for a highlight" :
    clip.ranking_method === "evolution_director_verified" ? "Model-verified · human review pending" : "Local review";
  text.append(el("p", label, "method"));
  if (clip.closing_cta) text.append(el("p","Closing line · "+clip.closing_cta));
  if (clip.cast_card) {
    const label = clip.cast_card;
    const evidence = el("details");
    evidence.append(el("summary", "Verify printed cast tag " + label.name + " " + label.handle));
    const video = card.querySelector("video");
    for (const at of label.frames_ms) {
      const sourceTime = at + (clip.window_start_ms || 0);
      const time = (sourceTime - clip.start_ms) / 1000;
      if (video && time >= 0 && sourceTime < clip.end_ms)
        evidence.append(button("Name card at " + time.toFixed(2) + "s", () => seekClip(video,time*1000)));
    }
    text.append(evidence);
  }
  if (clip.beats?.length === 4) {
    const beats = el("details");
    beats.append(el("summary", "Why these boundaries?"));
    const video = card.querySelector("video");
    clip.beats.forEach(([id, at, until], index) => {
      const title = ["Setup", "Turning point", "Payoff", "Last beat"][index] +
        " at " + sec(at-clip.start_ms) + "s (" + (id.startsWith("F") ? "frame" : "speech") + ")";
      beats.append(video ? button(title, () => seekClip(video,at-clip.start_ms)) : el("p",title));
    });
    text.append(beats);
  }
  if (clip.caption_lines?.length && clip.has_video) {
    const detail=el("details",undefined,"cue-list");
    const flagged=clip.caption_lines.filter(c=>c.flagged).length;
    const video=card.querySelector("video");
    const contents=el("div");
    detail.append(el("summary","Captions · "+clip.caption_lines.length+(flagged?" · "+flagged+" fast":"")));
    const entries=[];
    for (const cue of clip.caption_lines) {
      const item=button("",()=>{
        seekClip(video,cue.at_ms);
        video.scrollIntoView({block:"nearest"});
      });
      item.className=cue.flagged?"cue fast":"cue";
      const seconds=(cue.until_ms-cue.at_ms)/1000;
      item.append(el("small",sec(cue.at_ms)+"s · "+seconds.toFixed(2)+"s long"+
          (cue.flagged?" · Check speed":"")),el("span",cue.text));
      contents.append(item);
      entries.push(item);
    }
    if (flagged) {
      let onlyFast=false;
      const toggle=button("Show fast captions",()=>{
        onlyFast=!onlyFast;
        for (const [i,item] of entries.entries()) item.hidden=onlyFast && !clip.caption_lines[i].flagged;
        toggle.textContent=onlyFast?"Show all captions":"Show fast captions";
        contents.scrollTop=0;
      });
      detail.append(toggle);
    }
    video.addEventListener("timeupdate",()=>{
      if (!detail.open) return;
      const ms=video.currentTime*1000;
      clip.caption_lines.forEach((cue,i)=>entries[i].classList.toggle("current",ms>=cue.at_ms && ms<cue.until_ms));
    });
    detail.append(contents);
    text.append(detail);
  } else if (clip.description) {
    const detail=el("details");
    detail.append(el("summary","Read dialogue excerpt"),el("p",clip.description));
    text.append(detail);
  }
  if (clip.reason && clip.ranking_method === "batch_story") {
    const note = el("details");
    note.append(el("summary","Unverified model notes"),el("p","Check the footage before using this description."),el("p",clip.reason));
    text.append(note);
  } else if (clip.reason) text.append(el("p",clip.reason));
  if (clip.warnings?.length) text.append(el("p", clip.warnings.join(" "), "warning"));
  const actions = el("div", undefined, "clip-actions");
  if (clip.has_video) actions.append(link("Download MP4", root + "download"));
  if (!clip.source_released) actions.append(button("Trim and reframe", () => editClip(id, clip)));
  else text.append(el("p","Source section released. Enable Keep source sections for later edits.","hint"));
  const feedback=el("details");
  const note=el("textarea");
  note.maxLength=1000;
  note.rows=2;
  const noteKey = [id,clip.index,clip.revision].join("/");
  note.value=unsavedNotes.get(noteKey) ?? clip.feedback?.note ?? "";
  note.addEventListener("input",()=>{
    unsavedNotes.set(noteKey,note.value);
    feedback.firstChild.textContent="Choose a decision to save this note";
  });
  note.placeholder="What needs work? Optional";
  note.setAttribute("aria-label","Review note for clip "+clip.index);
  feedback.append(el("summary",unsavedNotes.has(noteKey) ? "Choose a decision to save this note" :
    note.value ? "Review note saved" : "Add a review note"),note);
  feedback.open=!!note.value;
  text.append(feedback);
  for (const [text, decision] of [["Approve","approve"],["Revisit","uncertain"],["Reject","reject"]]) {
    if (decision === "approve" && (!clip.has_video || clip.visual_disposition === "NEEDS_FRAMING")) continue;
    actions.append(button(text, async () => {
      const sent = note.value;
      const controls = actions.querySelectorAll("button");
      for (const b of controls) b.disabled=true;
      try {
        await post(root + "feedback", {decision,note:sent,revision:clip.revision || null});
        if (sent===note.value) unsavedNotes.delete(noteKey);
        if (state.job===id) await renderClips(id);
      } finally {
        for (const b of controls) b.disabled=false;
      }
    }));
  }
  text.append(actions);
  if (clip.feedback) text.append(el("p", "Saved · " + (clip.feedback.decision==="uncertain"?"Revisit":pretty(clip.feedback.decision)), "feedback-note"));
  card.append(text);
  return card;
}

const canvas = by("frame-canvas");

for (const [field,target] of [["caption-theme","edit-theme"],["caption-position","edit-position"],["sound-cue","edit-accent"]]) {
  for (const option of by(field).options) if (option.value !== "auto") by(target).add(option.cloneNode(true));
}
const clockFields = ["edit-start", "edit-end", "frame-time"];
function updateTrimClocks() {
  const [start, end] = clockFields.map(id => {
    const at = ms(id);
    const valid = Number.isSafeInteger(at) && at >= 0;
    by(id + "-clock").textContent = valid
      ? sourceClock(at) + "." + String(at % 1000).padStart(3, "0")
      : "";
    return valid ? at : null;
  });
  by("edit-length").textContent = start === null || end === null ? ""
    : end > start ? "Selected duration: " + sec(end - start) + " s"
    : "End time must be after start time.";
}
for (const id of clockFields) by(id).addEventListener("input", updateTrimClocks);

function editClip(id, clip) {
  for (const key of ["edit-theme","edit-position","edit-accent"]) by(key).value="";
  by("edit-accent-time").value=0;
  by("edit-title").value = clip.onscreen_title || "";
  by("edit-cta").value = clip.closing_cta || "";
  by("edit-captions").checked = !!clip.captions;
  state.edit = {id, clip, image:null, start:null, rects:{}};
  by("correct-captions").open = false;
  by("saved-caption-note").hidden = !clip.has_caption_edits;
  by("reset-caption-edits").checked = false;
  const fields = by("caption-fields");
  fields.replaceChildren();
  for (const [i, cue] of (clip.caption_lines || []).entries()) {
    const label = el("label", (i+1) + " · " + sec(cue.at_ms) + "–" + sec(cue.until_ms) + " s" +
      (cue.flagged ? " · Check timing" : ""));
    const field = el("input");
    field.value = cue.text;
    field.maxLength = 112;
    label.append(field);
    fields.append(label);
  }
  showCaptionSettings();
  by("context-panel").hidden = clip.ranking_method !== "batch_story";
  by("context-panel").open = false;
  by("context-request").value = "";
  by("context-confirm").checked = false;
  by("edit-start").value = clip.start_ms / 1000;
  by("frame-time").value = clip.start_ms / 1000;
  by("edit-end").value = clip.end_ms / 1000;
  updateTrimClocks();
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
    const payload = {start_ms:ms("edit-start"), end_ms:ms("edit-end"), revision:edit.clip.revision ?? null};
    if (input("edit-title") !== (edit.clip.onscreen_title || "")) payload.onscreen_title = input("edit-title");
    if (input("edit-cta") !== (edit.clip.closing_cta || "")) payload.closing_cta = input("edit-cta");
    const burn = by("edit-captions").checked;
    if (edit.clip.has_caption_edits) {
      if (by("reset-caption-edits").checked) payload.reset_caption_edits = true;
      else if (payload.start_ms !== edit.clip.start_ms || payload.end_ms !== edit.clip.end_ms || input("context-request"))
        throw new Error("Keep the same cut to preserve corrections, or select Reset corrected captions before trimming.");
    }
    const changes = {};
    for (const [i, field] of by("caption-fields").querySelectorAll("input").entries()) {
      if (field.value === edit.clip.caption_lines[i].text) continue;
      const value = field.value.trim().replace(/\s+/g, " ");
      if (!value) throw new Error("Enter text for caption " + (i+1) + ".");
      changes[i+1] = value;
    }
    if (Object.keys(changes).length) {
      if (payload.reset_caption_edits) throw new Error("Uncheck Reset corrected captions to save your changes.");
      if (!burn || payload.start_ms !== edit.clip.start_ms || payload.end_ms !== edit.clip.end_ms || input("context-request"))
        throw new Error("Keep captions on and times unchanged. Finish trimming or requesting a new cut before correcting text.");
      payload.caption_edits = changes;
    }
    if (burn !== !!edit.clip.captions) payload.captions = burn;
    if (burn && input("edit-theme")) payload.caption_style=input("edit-theme");
    if (burn && input("edit-position")) payload.caption_position=input("edit-position");
    if (input("edit-accent")) {
      payload.accent=input("edit-accent");
      payload.accent_ms=ms("edit-accent-time");
    }
    if (input("context-request")) {
      payload.context_request = input("context-request");
      payload.confirm_review = by("context-confirm").checked;
    }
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
function clearSourceInspection() {
  state.inspected=null;
  by("source-info").hidden=true;
  by("source-info").replaceChildren();
}
for (const field of ["source-url","media-url","source-start","source-end","feed-url"])
  by(field).addEventListener("input",()=>{
    resetSourceReview();
    if (field==="source-url") {
      clearSourceInspection();
      syncCampaignSources();
    }
  });
by("inspect-button").addEventListener("click", inspectSource);
function bytesLabel(n) {
  return n>=1073741824 ? (n/1073741824).toFixed(1)+" GiB" : (n/1048576).toFixed(1)+" MiB";
}
function showRecording() {
  const files = [...by("video-file").files];
  const size = original?.bytes ?? files.reduce((total,f)=>total+f.size,0);
  const name = original?.name || (files.length>1 ? files.length+" recordings" : files[0]?.name);
  by("video-name").textContent = "MP4, MOV, MKV, WebM, TS, AVI or M4V";
  by("selected-recording").hidden = !name;
  by("selected-name").textContent = name ? name+" · "+bytesLabel(size)+(original?" · Original stays in place":" · Copy") : "";
  const low = !original && Number.isFinite(copyBudget) && size>copyBudget;
  const note = by("recording-note");
  note.className = low ? "warning" : "hint";
  note.textContent = low ? "Copy exceeds the "+bytesLabel(copyBudget)+" available at startup. "+
    (by("original-choice").hidden ? "Choose a smaller file." : "Use Open original to avoid making a copy.") : "";
}
function resetSourceReview() {
  by("source-confirmed").checked=false;
  by("permission").checked=false;
}
by("choose-original").onclick = async () => {
  const pick=by("choose-original");
  if (by("start-job").disabled) return;
  pick.disabled=true;
  by("video-file").disabled=true;
  by("start-job").disabled=true;
  by("recording-note").textContent="Choose the recording in the desktop window.";
  try {
    const picked=(await post("/api/choose-recording",{})).recording;
    if (picked) {
      original=picked;
      by("video-file").value="";
      resetSourceReview();
    }
    showRecording();
  } catch(error) { announce(error.message,true,"recording-note"); }
  finally {
    pick.disabled=false;
    by("video-file").disabled=false;
    by("start-job").disabled=false;
  }
};
by("clear-recording").onclick=()=>{
  original=null;
  by("video-file").value="";
  resetSourceReview();
  showRecording();
};
by("video-file").addEventListener("change",()=>{
  if (by("video-file").files.length) original=null;
  resetSourceReview();
  showRecording();
});
function describeCount() {
  showCaptionSettings();
  const exact = input("count-mode") === "EXACT";
  const story = input("count-mode") === "STORY";
  const local = story && input("story-provider") !== "codex";
  by("yolox").disabled = !exact && !story;
  by("story-backend").hidden = !story;
  by("reasoning-calls").max = story ? 600 : 120;
  by("reasoning-seconds").max = story ? 36000 : 3600;
  by("local-hint").hidden = !local;
  by("codex-controls").hidden = local;
  by("provider-model").required = story && !local;
  const seconds = number("clip-count") * Math.max(number("duration-min"),number("campaign-min"));
  by("count-hint").textContent = story ?
    "Review setup, payoff and ending. No filler. Budget up to two model calls per 90 seconds. Adjust limits in AI editor options." : exact ?
    "Includes lower-confidence cuts when needed. " + (by("overlap").checked ? "Overlap allowed." :
      "Needs at least " + Math.ceil(seconds) + " seconds of usable footage.") :
    "Returns fewer clips when the quality threshold or review budget limits selection.";
}
for (const id of ["clip-count","duration-min","campaign-min","count-mode","overlap","story-provider"])
  by(id).addEventListener("input", describeCount);
describeCount();

function setMode(mode) {
  if (by("recording-fields").hidden !== (mode === "live")) resetSourceReview();
  const exact = by("count-mode").querySelector('[value="EXACT"]');
  by("count-mode").querySelector('[value="STORY"]').disabled = mode === "live";
  exact.disabled = mode === "live";
  if (mode === "live" && ["EXACT","STORY"].includes(input("count-mode"))) by("count-mode").value = "UP_TO";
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
  const rangeBefore = [input("source-start"),input("source-end")].join("\n");
  const fields = {aspect:p.aspect,resolution:p.resolution,layout:p.layout || "shorts",
    "clip-count":p.clips,"count-mode":p.mode,"campaign-min":p.campaign_min_ms/1000,"campaign-max":p.campaign_max_ms/1000,
    "source-start":p.source_start_ms == null ? "" : p.source_start_ms/1000,
    "source-end":p.source_end_ms == null ? "" : p.source_end_ms/1000,
    instructions:p.instructions,hardware:p.hardware,audio:p.audio_profile,"audio-track":p.audio_stream,
    "reasoning-calls":p.reasoning_calls ?? "", "reasoning-seconds":p.reasoning_seconds ?? 600,
    "duration-min":p.min_ms/1000,"duration-max":p.max_ms/1000,"duration-pref":p.preferred_ms == null ? "" : p.preferred_ms/1000};
  for (const [id,value] of Object.entries(fields)) if (value !== undefined && !Number.isNaN(value)) by(id).value = value;
  if (rangeBefore !== [input("source-start"),input("source-end")].join("\n")) resetSourceReview();
  by("dialogue-only").checked = !!p.dialogue_only;
  by("onscreen-title").checked = !!p.onscreen_title;
  by("closing-cta").value = p.closing_cta || "";
  if (p.allow_overlap !== undefined) by("overlap").checked = p.allow_overlap;
  if (p.use_yolox !== undefined) by("yolox").checked = p.use_yolox;
  describeCount();
  by("caption-theme").value=p.caption_style || "classic";
  by("caption-position").value=p.caption_position || "lower";
  by("sound-cue").value=p.cue || "off";
  by("cam-box").value=(p.facecam_roi || []).join(",");
  by("screen-box").value=(p.gameplay_roi || []).join(",");
  splitOptions();
  if (p.captions !== undefined) by("captions").checked = p.captions;
  showCaptionSettings();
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
  by("original-choice").hidden = !caps.original_picker;
  copyBudget = caps.copy_budget;
  showRecording();
  const driveHelp = " A directly downloadable public Drive original can be attempted; restricted files need an authorized local original.";
  if (!caps.youtube) by("import-hint").textContent = "For YouTube links, run Setup-YouTube.cmd once and restart Studio." + driveHelp;
  else if (!caps.javascript) by("import-hint").textContent = "YouTube import needs a supported Deno or Node.js runtime." + driveHelp;
  const localStory = caps.local_story;
  if (localStory) {
    const models = Object.keys(localStory.models).filter(k=>localStory.models[k]);
    const info = models.map(k=>"Qwen "+k.toUpperCase()).join(" + ");
    by("local-hint").textContent = !localStory.runtime ? "Local llama-server unavailable. Check your installation." :
      models.length === 0 ? "Local models unavailable. Check models/story or use an external editor." :
      info+" with vision found. "+(models.length === 2 ?
        "Auto switches to 9B when 4B needs another review. Models load one at a time." :
        "Only this model is available on this computer.");
    if (models.length===1 && input("story-provider")==="auto") by("story-provider").value=models[0];
  }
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
