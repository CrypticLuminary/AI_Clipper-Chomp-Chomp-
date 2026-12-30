// Offline component test. Exercise the shipped Studio handlers with a small
// DOM double and job data from the Python store. No browser or user session.
const fs = require("node:fs");
const assert = require("node:assert/strict");
const data = JSON.parse(fs.readFileSync(0,"utf8"));
const html = fs.readFileSync("chomp/studio/static/index.html","utf8");
const source = fs.readFileSync("chomp/studio/static/studio.js","utf8");
const controls = {};
class Element {
  constructor(tag, text="", value=""){
    this.tag=tag;this.textContent=text;this.value=value;this.children=[];this.files=[];
    this.isConnected=true;this.checked=false;this.classList={toggle(){}};
    this.handlers={};this.readyState=0;this.networkState=1;
  }
  get value(){return this._value;}
  set value(v){this._value=String(v);}
  setAttribute(k,v){this[k]=v;}
  addEventListener(k,v){(this.handlers[k]??=[]).push(v);}
  async fire(k){
    for(const fn of this.handlers[k]||[]) await fn({preventDefault(){}});
    if(this["on"+k]) await this["on"+k]();
  }
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  get firstChild(){return this.children[0];}
  get options(){return this.children;}
  add(o){if(!this.children.length)this.value=o.value;this.append(o);}
  cloneNode(){return new Element(this.tag,this.textContent,this.value);}
  closest(){return this.parent??=new Element("details");}
  querySelectorAll(tag){return this.children.flatMap(c=>typeof c==="string"?[]:
    [...(c.tag===tag?[c]:[]),...c.querySelectorAll(tag)]);}
  querySelector(tag){
    const value=tag.match(/^\[value="([^"]+)"\]$/)?.[1];
    return value===undefined ? this.querySelectorAll(tag)[0] : this.children.find(c=>c.value===value);
  }
  scrollIntoView(){this.seen=true;}
  pause(){this.paused=true;}
  load(){this.readyState=1;this.onloadedmetadata?.();}
  remove(){}
  showModal(){this.open=true;}
  close(){this.open=false;}
  focus(){this.focused=true;}
  createTHead(){return this;} createTBody(){return this;}
  insertRow(){const r=new Element("tr");this.append(r);return r;}
  insertCell(){const c=new Element("td");this.append(c);return c;}
}
for(const [,tag,attr,id] of html.matchAll(/<(\w+)([^>]*\sid="([^"]+)"[^>]*)>/g)){
  const c=controls[id]=new Element(tag,"",attr.match(/value="([^"]*)"/)?.[1]||"");
  c.hidden=/\shidden\b/.test(attr);c.checked=/\schecked\b/.test(attr);
}
for(const [,key,list] of html.matchAll(/<select id="([^"]+)"[^>]*>([\s\S]*?)<\/select>/g)){
  for(const [,attrs,title] of list.matchAll(/<option([^>]*)>(.*?)<\/option>/g)){
    const value=attrs.match(/value="([^"]*)"/)?.[1]??title;
    controls[key].add(new Element("option",title,value));
    if(attrs.includes("selected"))controls[key].value=value;
  }
}
const ui=id=>{assert(controls[id],"Missing control "+id);return controls[id];};
const document={createElement:t=>new Element(t),getElementById:ui,querySelectorAll:()=>[],
  querySelector:()=>({value:"recording"})};
const history={replaceState(){}},location={hash:"",search:""};
const Option=class extends Element{constructor(t,v){super("option",t,v);}};
const FileReader=class{readAsDataURL(f){this.result="data:application/pdf;base64,"+f.data;this.onload();}};
let submitted=null;
let correction=null;
let visibleJob=data.job;
let visibleResults=data.results;
const endpoint="/api/jobs/"+data.job.id;
const fetch=async (url,{body}={})=>{
  let result;
  if(url==="/api/session") result={token:"test",capabilities:{original_picker:true,copy_budget:3000000000},presets:{}};
  else if(url==="/api/jobs" && !body) result={jobs:data.history};
  else if(url==="/api/choose-recording") result={recording:data.recording};
  else if(url==="/api/source") {
    assert.match(JSON.parse(body).source,/drive\.google\.com/);
    result={source:{platform:"google_drive", canonical_url:JSON.parse(body).source,live_status:"completed"},
      media_availability:"attached_media_possible",embed:null};
  }
  else if(url==="/api/campaign-documents") {
    assert.deepEqual(JSON.parse(body).documents.map(d=>d.name),data.brief.documents);
    result=data.brief;
  }
  else if(url==="/api/requirements") result={};
  else if(url==="/api/jobs" && body) {submitted=JSON.parse(body);result=data.job;}
  else if(url===endpoint)result=visibleJob;
  else if(url===endpoint+"/clips")result=visibleResults;
  else if(url===endpoint+"/clips/1/revise"){correction=JSON.parse(body);result={id:"revision"};}
  else throw new Error("Unexpected request "+url);
  return {ok:true,json:async()=>result};
};
const setInterval=()=>{};
eval(source);
(async()=>{
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(ui("original-choice").hidden,false,ui("form-message").textContent);
  ui("video-file").files=[{name:data.recording.name,size:data.recording.bytes}];
  await ui("video-file").fire("change");
  assert.match(ui("recording-note").textContent,/exceeds/);
  await ui("choose-original").fire("click");
  assert.match(ui("selected-name").textContent,/Original stays in place/);
  ui("video-file").files=[];
  ui("campaign-files").files=data.brief.documents.map(name=>({name,size:20,data:"Zml4dHVyZQ=="}));
  await ui("campaign-files").fire("change");
  assert.equal(ui("campaign-confirmations").hidden,false,ui("form-message").textContent);
  assert.equal(ui("campaign-profile").closest().open,false);
  assert(ui("captions").checked);
  await ui("job-form").fire("submit");
  assert(!submitted && ui("campaign-reviewed").focused,ui("form-message").textContent);
  ui("campaign-reviewed").checked=true;
  ui("rights-ref").value="Isolated component test";ui("permission").checked=true;
  await ui("job-form").fire("submit");
  assert(submitted,ui("form-message").textContent);
  assert.equal(submitted.original_key,data.recording.key);
  assert(!submitted.local_file && !submitted.upload);
  assert.equal(submitted.requirements.clips,5);
  assert.equal(submitted.requirements.layout,"fit");
  assert.equal(submitted.requirements.resolution,1080);
  assert.equal(submitted.requirements.caption_style,"minimal");
  ui("resolution").value="720";
  await ui("resolution").fire("change");
  await ui("campaign-files").fire("change");
  assert.equal(ui("resolution").value,"720");
  await ui("detach-campaign").fire("click");
  assert.equal(ui("layout").value,"shorts");
  assert.equal(ui("resolution").value,"720");
  assert.equal(ui("campaign-confirmations").hidden,true);
  const baseline=submitted;
  ui("campaign-profile").value=JSON.stringify(data.alternatives.profile);
  await ui("campaign-profile").fire("input");
  assert.equal(ui("campaign-source-picker").hidden,false);
  assert.equal(ui("source-confirmed").disabled,true);
  const [first,second]=data.alternatives.profile.sources;
  ui("campaign-source").value=second.url;
  await ui("campaign-source").fire("change");
  assert.equal(ui("source-url").value,second.url);
  assert(!ui("source-confirmed").checked && !ui("permission").checked);
  ui("campaign-reviewed").checked=true;
  ui("source-confirmed").checked=true;
  ui("permission").checked=true;
  ui("campaign-profile").value=JSON.stringify(data.alternatives.profile,null,2);
  await ui("campaign-profile").fire("input");
  assert(!ui("campaign-reviewed").checked && !ui("source-confirmed").checked && !ui("permission").checked);
  ui("campaign-reviewed").checked=true;
  ui("source-confirmed").checked=true;
  ui("permission").checked=true;
  await ui("job-form").fire("submit");
  assert.equal(submitted.campaign.sources.find(r=>r.url===second.url).rights_state,"confirmed");
  assert.equal(submitted.campaign.sources.find(r=>r.url===first.url).rights_state,"unknown");
  ui("campaign-source").value=first.url;
  await ui("campaign-source").fire("change");
  assert(!ui("source-confirmed").checked && !ui("permission").checked);
  await ui("detach-campaign").fire("click");
  submitted=baseline;
  ui("source-url").value="https://drive.google.com/file/d/abcdef1234567890/view";
  await ui("source-url").fire("input");
  await ui("inspect-button").fire("click");
  assert(ui("source-info").querySelectorAll("a").some(a=>a.textContent==="Open in Google Drive"));
  assert(ui("source-info").querySelectorAll("p").some(p=>p.textContent.includes("Restricted")));
  ui("source-url").value="";
  await ui("source-url").fire("input");
  assert(ui("source-info").hidden);
  ui("find-job").value="nonexistent";
  await ui("find-job").fire("input");assert(!ui("history-empty").hidden);
  ui("find-job").value=data.recording.name;
  await ui("find-job").fire("input");
  const job=ui("jobs").children.find(c=>c.firstChild.textContent.includes(data.job.id.slice(0,8)));
  assert(job);
  visibleJob={...data.job,status:"running",stage:"transcribing",produced:undefined,
    progress:{transcript_completed_ms:480000,transcript_total_ms:1034495}};
  await job.fire("click");
  assert.equal(ui("status").children[1].textContent,"00:08:00 of 00:17:14 transcribed");
  assert.equal(ui("progress-panel").hidden,false);
  assert.equal(Number(ui("stage-progress").value),480000);
  assert.equal(Number(ui("stage-progress").max),1034495);
  visibleJob={...visibleJob,stage:"running_story_editor",
    progress:{model:"4b",scene_number:7,scenes_total:12,scenes_reviewed:1}};
  await job.fire("click");
  assert.equal(ui("status").children[0].textContent,"Running story editor");
  assert.match(ui("status").children[1].textContent,/Qwen 4B.*Timeline scene 7 of 12.*1 of 12 scenes reviewed/);
  assert.equal(Number(ui("stage-progress").value),1);
  assert.equal(Number(ui("stage-progress").max),12);
  visibleJob=data.job;
  await job.fire("click");
  assert(ui("results").seen,ui("result-note").textContent);
  assert.match(ui("result-note").textContent,/^5 clips ready for review/);
  assert(ui("progress-panel").hidden);
  assert.equal(ui("metric-ready").textContent,"5");
  assert.equal(ui("metric-diagnostic").textContent,"0");
  assert.equal(ui("status").children[2].textContent,"00:02:30 elapsed");
  assert.equal(ui("clip-list").children.length,5);
  for (const key of ["timing","creator","pending","all"]){
    ui("clip-filter").value=key;await ui("clip-filter").fire("change");
    assert.equal(ui("clip-list").children.length,key==="timing"||key==="creator"?4:5,key);
  }
  const watch=ui("video-review").querySelectorAll("button").find(b=>b.textContent.endsWith(" fast"));
  await watch.fire("click");
  const player=ui("clip-list").querySelector("video");
  assert.equal(player.currentTime,data.results.clips[0].video_review.timing.at_ms/1000);
  for (const [i,card] of ui("clip-list").children.entries()){
    const entries=card.querySelectorAll("button").filter(b=>b.className?.startsWith("cue"));
    const cues=data.results.clips[i].caption_lines;
    assert.equal(entries.length,cues.length);
    const fast=card.querySelectorAll("button").find(b=>b.textContent==="Show fast captions");
    if (fast) await fast.fire("click");
    for(const [n,button] of entries.entries()){
      if (fast) assert.equal(button.hidden,!cues[n].flagged);
      if(!button.hidden){
        await button.fire("click");
        assert.equal(card.querySelector("video").currentTime,cues[n].at_ms/1000);
      }
    }
  }
  const trim = ui("clip-list").querySelectorAll("button").find(b=>b.textContent==="Trim and reframe");
  await trim.fire("click");
  assert(ui("edit-dialog").open);
  assert.equal(ui("edit-start-clock").textContent,"00:00:12.000");
  assert.equal(ui("frame-time-clock").textContent,"00:00:12.000");
  assert.equal(ui("correct-captions").hidden,false);
  const field=ui("caption-fields").querySelector("input");
  assert.equal(field.value,data.results.clips[0].caption_lines[0].text);
  field.value="Updated words";
  await ui("edit-form").fire("submit");
  assert.deepEqual(correction?.caption_edits,{"1":"Updated words"},ui("edit-error").textContent);
  assert.equal(correction.revision,null);
  await trim.fire("click");
  for (const [id,value] of [["edit-start","2310.72"],["edit-end","2320.721"],["frame-time","3600.001"]]){
    ui(id).value=value;
    await ui(id).fire("input");
    assert.equal(ui(id).value,value);
  }
  assert.equal(ui("edit-start-clock").textContent,"00:38:30.720");
  assert.equal(ui("edit-end-clock").textContent,"00:38:40.721");
  assert.equal(ui("frame-time-clock").textContent,"01:00:00.001");
  assert.equal(ui("edit-length").textContent,"Selected duration: 10.001 s");
  ui("edit-end").value="0";await ui("edit-end").fire("input");
  assert.match(ui("edit-length").textContent,/after start/);
  ui("edit-end").value="";await ui("edit-end").fire("input");
  assert.equal(ui("edit-end-clock").textContent,"");
  assert.equal(ui("edit-length").textContent,"");
  const note=ui("clip-list").querySelector("textarea");
  note.value="Check speaker change";await note.fire("input");
  ui("clip-sort").value="time";await ui("clip-sort").fire("change");
  assert(ui("clip-list").querySelectorAll("textarea").some(c=>c.value==="Check speaker change"));
  const rows=data.results.clips;
  visibleResults={clips:[
    {...rows[0],visual_disposition:"NEEDS_FRAMING"},
    {...rows[1],has_video:false,captions:false},
    {...rows[2],revision:"revised"},
    ...rows.slice(3)
  ],count_result:{mode:"EXACT",framing_diagnostics:1,produced:4,shortfall:1,explanation:"Insufficient qualifying cuts."}};
  await job.fire("click");
  assert.match(ui("result-note").textContent,/^3 exact-count drafts ready for review/);
  assert.match(ui("result-note").textContent,/1 framing diagnostic/);
  assert.match(ui("result-note").textContent,/1 clip without a preview/);
  assert.equal(ui("metric-ready").textContent,"3");
  assert.equal(ui("metric-diagnostic").textContent,"1");
  assert.equal(ui("metric-missing").textContent,"1");
  for (const key of ["diagnostic","missing","all"]) {
    ui("clip-filter").value=key; await ui("clip-filter").fire("change");
    assert.equal(ui("clip-list").children.length,key==="all"?5:1,key);
  }
  assert.match(ui("result-note").textContent,/Original run: Shortfall 1\./);
  assert.equal(ui("clip-list").children.length,5);
  assert.equal(ui("download-all").hidden,false);
  assert(ui("clip-list").children[0].querySelectorAll("button").some(b=>b.textContent==="Trim and reframe"));
  assert(ui("clip-list").children[0].querySelectorAll("a").some(a=>a.textContent==="Download MP4"));
  for (const i of [0,1]) {
    const buttons=ui("clip-list").children[i].querySelectorAll("button").map(b=>b.textContent);
    assert(!buttons.includes("Approve"));
    assert(buttons.includes("Revisit") && buttons.includes("Reject"));
  }
  assert(ui("clip-list").children[2].querySelectorAll("button").some(b=>b.textContent==="Approve"));

  visibleResults={clips:[{...rows[0],revision:"fixed"}],count_result:{mode:"EXACT",framing_diagnostics:1,produced:0}};
  await job.fire("click");
  assert.match(ui("result-note").textContent,/^1 exact-count draft[s]? ready for review/);
  assert.match(ui("result-note").textContent,/Original run recorded 1 framing diagnostic/);

  visibleResults={clips:[],count_result:{mode:"EXACT",framing_diagnostics:2,produced:0,shortfall:5,explanation:"Insufficient qualifying cuts."}};
  await job.fire("click");
  assert.match(ui("result-note").textContent,/No candidates met the requirements/);
  assert.match(ui("result-note").textContent,/Original run recorded 2 framing diagnostics/);
  assert.equal(ui("download-all").hidden,true);
  console.log(JSON.stringify({submitted,screen:ui("decision-count").textContent}));
})().catch(err=>{console.error(err);process.exitCode=1;});
