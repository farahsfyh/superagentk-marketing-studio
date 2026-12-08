/* Optional Streamlit review transport. The standalone app continues to use HTTP. */
(() => {
  if (window.parent === window || !location.pathname.includes('/component/')) return;
  document.documentElement.classList.add('streamlit-review');
  const nativeFetch = window.fetch.bind(window);
  const hostURL = new URL(new URLSearchParams(location.search).get('streamlitUrl') || location.origin+'/');
  const hostedMedia = value => {
    if(typeof value==='string' && value.startsWith('/media/')) return new URL(value.slice(1),hostURL).href;
    if(Array.isArray(value)) return value.map(hostedMedia);
    if(value && typeof value==='object') return Object.fromEntries(Object.entries(value).map(([key,item])=>[key,hostedMedia(item)]));
    return value;
  };
  const queue = [];
  let pending = null, ready = false, media = {}, fonts = {};
  const send = (type, payload = {}) => parent.postMessage({isStreamlitMessage:true,type,...payload}, '*');
  const next = () => {
    if (!ready || pending || !queue.length) return;
    pending = queue.shift();
    send('streamlit:setComponentValue', {dataType:'json',value:pending.request});
  };
  window.brandStudioHost = {
    mediaURL:key => media[key] || '', fontURL:id => fonts[id] || '',
  };
  window.fetch = async (input, options = {}) => {
    const path = typeof input === 'string' ? input : input.url;
    if (!path.startsWith('/api/')) return nativeFetch(input,options);
    const body = options.body;
    let encoded = null;
    if (body != null) {
      const bytes = body instanceof Blob ? new Uint8Array(await body.arrayBuffer()) : new TextEncoder().encode(body);
      if (bytes.length > 20*1024*1024) return new Response(JSON.stringify({error:'For this review preview, upload files below 20 MB.'}),{status:413});
      const parts=[];
      for(let i=0;i<bytes.length;i+=32768) parts.push(String.fromCharCode(...bytes.subarray(i,i+32768)));
      encoded=btoa(parts.join(''));
    }
    return new Promise((resolve,reject) => {
      queue.push({request:{id:crypto.randomUUID(),path,method:options.method||'GET',body:encoded,headers:{'Content-Type':new Headers(options.headers).get('Content-Type')||'application/octet-stream'}},resolve,reject});
      next();
    });
  };
  addEventListener('message',event => {
    if(event.source!==parent || event.data?.type!=='streamlit:render') return;
    const args=event.data.args||{};
    media=hostedMedia(args.media||{});fonts=hostedMedia(args.fonts||{});ready=true;
    const response=args.response;
    if(pending && response?.id===pending.request.id) {
      const current=pending;pending=null;
      current.resolve(new Response(JSON.stringify(hostedMedia(response.body)),{status:response.status,headers:{'Content-Type':'application/json'}}));
    }
    next();
  });
  // Keep scrolling inside the studio, so navigation and form focus stay predictable.
  addEventListener('DOMContentLoaded',()=>send('streamlit:setFrameHeight',{height:900}));
  send('streamlit:componentReady',{apiVersion:1});
})();

const $ = (id) => document.getElementById(id);
const app = $("app");
// Async screens and conditional fields share the same required-field treatment.
function showRequiredFieldMarkers() {
  for (const control of app.querySelectorAll('[aria-required="true"]:not([required])')) {
    control.removeAttribute("aria-required");
  }
  for (const marker of app.querySelectorAll(".auto-required-marker")) {
    if (!marker.closest("label")?.querySelector("[required]")) marker.remove();
  }
  for (const control of app.querySelectorAll("input[required], select[required], textarea[required]")) {
    if (control.type === "hidden") continue;
    control.setAttribute("aria-required", "true");
    const label = control.closest("label");
    if (!label || label.querySelector(".required-marker")) continue;
    let title = [...label.children].find(child => child.tagName === "SPAN");
    if (!title) {
      title = document.createElement("span");
      for (const node of [...label.childNodes]) if (node.nodeType === Node.TEXT_NODE) title.append(node);
      label.prepend(title);
    }
    const marker = document.createElement("span");
    marker.className = "required-marker auto-required-marker";
    marker.textContent = " *";
    marker.setAttribute("aria-hidden", "true");
    title.append(marker);
  }
}
new MutationObserver(showRequiredFieldMarkers).observe(app, {
  childList: true, subtree: true, attributes: true, attributeFilter: ["required"],
});
let catalog,
  starterTemplates,
  state,
  project,
  screen = "home",
  tabName = "style",
  history = [],
  playing = false,
  time = 0,
  lastTick = 0,
  saveTimer,
  toastTimer,
  selectedClip = 0,
  renderToken = 0;
let compiledTimeline = null,
  compiledSignature = "",
  timelineTimer;
let audition = null;
let styleSection = "theme";
let uploadReport = null,
  uploadBusy = false;
const cache = new Map(),
  fontCache = new Set();
let musicPlayer = null;
const mediaURL = (key) => window.brandStudioHost ? window.brandStudioHost.mediaURL(key) : "/media/" + key;
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function append(parent, ...children) {
  parent.append(...children);
  return parent;
}
function button(text, action, cls = "") {
  const b = el("button", text, cls);
  b.onclick = action;
  return b;
}
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 6000);
}
async function api(path, body) {
  const r = await fetch(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Editor-Request": "1",
          },
          body: JSON.stringify(body),
        },
  );
  const data = await r.json();
  if (!r.ok)
    throw Error(
      data.error || "The local server could not complete this request.",
    );
  return data;
}
const RATIOS = [
  { id: "9:16", name: "Vertical", width: 1080, height: 1920 },
  { id: "4:5", name: "Portrait", width: 1080, height: 1350 },
  { id: "1:1", name: "Square", width: 1080, height: 1080 },
  { id: "16:9", name: "Landscape", width: 1920, height: 1080 },
];
function currentPalette() {
  const base =
    catalog.palettes.find((p) => p.id === project?.palette) ||
    catalog.palettes[0];
  return { ...base, ...(project?.custom_palette || {}) };
}
function textStyleControls(body) {
  body.append(el("h3", "Text style", "section-head"));
  const choices = el("div", undefined, "text-style-grid");
  for (const [id, name] of [
    ["label", "Rounded label"],
    ["clean", "Clean + shadow"],
    ["outline", "Outlined"],
    ["lower-third", "Lower third"],
  ]) {
    const b = button(
      "",
      () => styleChange(() => (project.text_preset = id), true),
      "text-style-choice" +
        ((project.text_preset || "label") === id ? " selected" : ""),
    );
    const sample = el("span", "Your story", "style-sample " + id);
    const palette = currentPalette();
    sample.style.setProperty("--sample-bg", palette.background);
    sample.style.setProperty("--sample-text", palette.text);
    sample.style.setProperty("--sample-accent", palette.accent);
    append(b, sample, el("small", name));
    choices.append(b);
  }
  body.append(choices);
  const row = el("div", undefined, "actions");
  for (const [weight, name] of [
    [400, "Regular"],
    [700, "Bold"],
  ])
    row.append(
      button(
        name,
        () => styleChange(() => (project.font_weight = weight), true),
        (project.font_weight || 400) === weight ? "primary small" : "small",
      ),
    );
  body.append(row);
  const sizeText = el(
    "small",
    Math.round((project.font_scale || 1) * 100) + "%",
  );
  const size = makeInput(
    body,
    "Text size",
    project.font_scale || 1,
    (value) =>
      styleChange(() => {
        project.font_scale = Number(value);
        sizeText.textContent = Math.round(Number(value) * 100) + "%";
      }),
    "range",
  );
  size.min = 0.7;
  size.max = 1.5;
  size.step = 0.05;
  body.append(sizeText);
  const shadow = el("label", undefined, "check");
  const check = el("input");
  check.type = "checkbox";
  check.checked = project.text_shadow !== false;
  check.onchange = () =>
    styleChange(() => (project.text_shadow = check.checked));
  append(shadow, check, el("span", "Soft shadow (clean / outline)"));
  body.append(shadow);
}
function downloadText(name,value){const url=URL.createObjectURL(new Blob([value],{type:'text/plain;charset=utf-8'}));const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function brandControls(body){
  body.append(el('h3','Client brand kit'),el('p','Keep each company’s branding separate. These details are reused across templates.'));
  const saved=el('div',undefined,'brand-kit-list');
  for(const kit of Object.values(state.brand_kits||{}))saved.append(button(kit.name,()=>styleChange(()=>{Object.assign(project,structuredClone(kit.settings));project.brand=structuredClone(kit.brand);project.cta=kit.brand.cta||'';},true),'font-card'));
  body.append(saved,button('Try AITraining2U editorial sample',()=>styleChange(()=>{project.font='editorial';project.caption_font='clean';project.custom_palette={background:'#f5f0e8',text:'#1c2038',accent:'#ec4899'};project.caption_highlight='#e5ff00';project.text_preset='label';project.font_weight=700;},true),'small'));
  body.append(el('small','Sample styling only. No company name, URL or training claim is inserted.'));
  project.brand||={name:'',website:'',cta:''};
  for(const [key,label] of [['name','Company / client name'],['website','Client website'],['cta','Client call to action']])makeInput(body,label,project.brand[key]||'',value=>change(()=>{project.brand[key]=value;if(key==='cta')project.cta=value;}));
  const kitName=makeInput(body,'Save kit as','',()=>{});
  body.append(button('Save client brand kit',async()=>{try{const kit=await api('/api/brand-kits',{name:kitName.value,draft:project});state.brand_kits||={};state.brand_kits[kit.id]=kit;toast('Client brand kit saved.');render();}catch(e){toast(e.message);}},'small'));
  const wrap=el('label','Caption / speaker font');const select=el('select');
  for(const font of [...catalog.fonts,...state.assets.filter(a=>a.kind==='font').map(a=>({id:a.key,name:a.name}))]){const o=el('option',font.name);o.value=font.id;select.append(o);}select.value=project.caption_font||project.font;
  select.onchange=()=>styleChange(()=>project.caption_font=select.value);wrap.append(select);body.append(wrap);
  makeInput(body,'Caption keyword highlight',project.caption_highlight||currentPalette().accent,value=>styleChange(()=>project.caption_highlight=value),'color');
}

function cueRows(cues){return cues.map(c=>`${Number(c.start).toFixed(3)} | ${Number(c.end).toFixed(3)} | ${c.text}`).join('\n');}
function resetTranscriptReview(target){target.reviewed=false;document.querySelectorAll('[data-transcript-review]').forEach(input=>{if(input.reviewTarget===target)input.checked=false;});}
function updateTranscriptText(target){target.transcript=target.cues.map(c=>c.text).join(' ');target.captions=cueRows(target.cues);resetTranscriptReview(target);}
function cueEditor(body,target){
  body.append(el('p','Correct the recognised words below. Use up to four words (or 24 Chinese characters) per row. Text and timing edits update captions too. Timings are relative to the selected speech start.'));
  for(const [i,cue] of target.cues.entries()){
    const row=el('div',undefined,'transcript-cue');
    markRequired(makeInput(row,'Start '+(i+1),cue.start,v=>change(()=>{cue.start=v;updateTranscriptText(target);}),'number')).step=.01;
    markRequired(makeInput(row,'End '+(i+1),cue.end,v=>change(()=>{cue.end=v;updateTranscriptText(target);}),'number')).step=.01;
    const label=el('label','Transcript / caption '+(i+1));const area=el('textarea');area.value=cue.text;
    area.oninput=()=>change(()=>{cue.text=area.value;updateTranscriptText(target);});label.append(area);markRequired(area);row.append(label);
    row.append(button('Delete row',()=>change(()=>{target.cues.splice(i,1);updateTranscriptText(target);},true),'small'));body.append(row);
  }
  body.append(button('Add transcript row',()=>change(()=>{const end=target.cues.at(-1)?.end||0;target.cues.push({start:end,end:end+.5,text:''});updateTranscriptText(target);},true),'small'));
}
function transcriptionControls(body,target,key,start,end){
  const languageLabel=el('label','Spoken language');const language=el('select');
  for(const [value,name] of Object.entries(catalog.transcription_languages||{ms:'Malay',en:'English',zh:'Chinese (Mandarin)'})){const option=el('option',name);option.value=value;language.append(option);}
  language.value=target.transcription_language||'ms';language.onchange=()=>change(()=>target.transcription_language=language.value);
  languageLabel.append(language);markRequired(language);body.append(languageLabel);
  body.append(button(target.transcription_job?'Transcribe again':'Transcribe speech',async()=>{
    try{const job=await api('/api/transcriptions',{key:target.key||key,language:target.transcription_language||'ms',in:target.in,out:target.out});
      state.transcriptions||={};state.transcriptions[job.id]=job;change(()=>target.transcription_job=job.id,true);
    }catch(e){toast(e.message);}
  },'small'));
  const box=el('div',undefined,'transcription-progress');box.dataset.transcriptionJob=target.transcription_job||'';
  const refresh=()=>{
    const job=state.transcriptions?.[target.transcription_job];const signature=JSON.stringify([job?.status,job?.error]);
    if(box.dataset.statusSignature===signature)return;box.dataset.statusSignature=signature;box.replaceChildren();
    if(!job)return;
    const labels={queued:'Queued for transcription',extracting:'Preparing original audio…',loading_model:'Loading the speech model. The first download can take a few minutes…',transcribing:'Recognising speech and word timings…',ready:'Transcript ready. Review and apply it below.',failed:job.error||'Transcription failed. Retry or edit manually.'};
    const status=el('p',labels[job.status]||job.status);status.setAttribute('role','status');box.append(status);
    if(job.status==='ready'){
      box.append(el('p',job.result.text));
      box.append(button('Use this transcript and captions',()=>{
        if(job.key!==(target.key||key)||job.in!==target.in||job.out!==target.out)return toast('The selected source or speech range changed. Transcribe this range again.');
        change(()=>{if(job.language==='zh'&&catalog.fonts.some(f=>f.id==='cjk'))project.caption_font='cjk';target.cues=structuredClone(job.result.cues);target.transcript=job.result.text;target.captions=job.result.captions;target.reviewed=false;
          target.transcription_source={job_id:job.id,key:job.key,in:job.in,out:job.out,language:job.language,engine:job.result.engine};},true);
      },'primary'));
      box.append(el('small','Applying replaces the current transcript and captions. Undo restores your previous edit.'));
    }
  };
  box.refreshTranscription=refresh;refresh();body.append(box);
}
function transcriptPanel(body){
  body.append(el('h3','Transcription'),el('p','Choose the spoken language, generate a transcript, then correct the words and timings. Audio is processed locally. Chinese means Mandarin; this does not translate speech.'));
  project.transcripts||={};
  const videos=[...new Map(selected().filter(a=>a.kind==='video'&&a.audio).map(a=>[a.key,a])).values()];
  if(!videos.length){body.append(el('p','Add a video with speech to transcribe it.'));return;}
  for(const video of videos){
    const box=el('section',undefined,'interview-answer');box.append(el('h3',video.name));
    const target=project.transcripts[video.key]||={in:0,out:Math.min(900,video.duration),cues:[],reviewed:false};
    makeInput(box,'Speech start (source seconds)',target.in,v=>change(()=>{target.in=v;resetTranscriptReview(target);}),'number').step=.01;
    makeInput(box,'Speech end (source seconds)',target.out,v=>change(()=>{target.out=v;resetTranscriptReview(target);}),'number').step=.01;
    transcriptionControls(box,target,video.key,target.in,target.out);
    cueEditor(box,target);
    if(target.cues.length){
      const label=el('label',undefined,'check'),check=el('input');check.type='checkbox';check.checked=target.enabled===true;
      check.onchange=()=>change(()=>target.enabled=check.checked);append(label,check,el('span','Show these captions in this video'));box.append(label);
      const review=el('label',undefined,'check'),verified=el('input');verified.type='checkbox';verified.checked=target.reviewed===true;verified.dataset.transcriptReview='1';verified.reviewTarget=target;
      verified.onchange=()=>change(()=>target.reviewed=verified.checked);append(review,verified,el('span','I reviewed the words and caption timings'));box.append(review);
    }
    if(target.transcript)box.append(button('Download transcript',()=>downloadText('transcript.txt',target.transcript),'small'));
    body.append(box);
  }
}

function markRequired(input){input.required=true;input.setAttribute('aria-required','true');input.parentElement.insertBefore(el('span',' *','required-marker'),input);return input;}
function interviewControls(body){
  project.interview||={questions:[],answers:[],subtitles:true,show_names:false};const edit=project.interview;
  const status=el('p','Add questions and complete answers to compile the interview preview.','interview-status');status.id='interview-status';body.append(status);
  body.append(el('h3','Paper edit: question by question'),el('p','Use reviewed transcripts to choose complete answers. Generate speech transcripts below or enter them manually. Review the words and timing; final-render re-transcription remains pending. Speaker identity is never inferred.'));
  function check(parent,label,value,update){const wrap=el('label',undefined,'check'),input=el('input');input.type='checkbox';input.checked=value;input.onchange=()=>change(()=>update(input.checked));append(wrap,input,el('span',label));parent.append(wrap);return input;}
  check(body,'Include captions (review recognised or manual timing)',edit.subtitles!==false,v=>edit.subtitles=v);
  check(body,'Show names only if every name is confirmed; otherwise roles only',edit.show_names===true,v=>edit.show_names=v);
  for(const [index,q] of edit.questions.entries()){
    const row=el('div',undefined,'interview-question');const questionInput=makeInput(row,'Question '+(index+1),q.text,v=>change(()=>q.text=v));markRequired(questionInput);
    row.append(button('Remove question',()=>change(()=>{edit.questions.splice(index,1);},true),'small'));body.append(row);
  }
  body.append(button('Add question',()=>change(()=>edit.questions.push({id:crypto.randomUUID(),text:''}),true),'small'));
  for(const [index,answer] of edit.answers.entries()){
    const box=el('div',undefined,'interview-answer');box.append(el('h3','Answer '+(index+1)));
    transcriptionControls(box,answer,answer.key,answer.in,answer.out);
    function update(field,value){change(()=>{answer[field]=value;resetTranscriptReview(answer);});}
    const sourceWrap=el('label','Source interview');const source=el('select');
    for(const item of selected().filter(a=>a.kind==='video')){const o=el('option',item.name);o.value=item.key;source.append(o);}source.value=answer.key;source.onchange=()=>update('key',source.value);sourceWrap.append(source);markRequired(source);box.append(sourceWrap);
    const questionWrap=el('label','Group under question');const question=el('select');question.append(el('option','Choose a question'));
    for(const q of edit.questions){const o=el('option',q.text||'Untitled question');o.value=q.id;question.append(o);}question.value=answer.question||'';question.onchange=()=>update('question',question.value);questionWrap.append(question);markRequired(question);box.append(questionWrap);
    markRequired(makeInput(box,'Speech start (seconds)',answer.in||0,v=>update('in',v),'number')).step=.01;
    markRequired(makeInput(box,'Speech end (seconds)',answer.out||0,v=>update('out',v),'number')).step=.01;
    markRequired(makeInput(box,'Confirmed speaker role',answer.role||'',v=>update('role',v)));
    makeInput(box,'Name (optional)',answer.name||'',v=>update('name',v));
    makeInput(box,'Company (optional)',answer.company||'',v=>update('company',v));
    check(box,'Name verified',answer.name_confirmed===true,v=>{answer.name_confirmed=v;resetTranscriptReview(answer);});
    if(answer.cues){cueEditor(box,answer);box.append(button('Switch to manual transcript / caption rows',()=>change(()=>{delete answer.cues;delete answer.transcription_source;},true),'small'));}else{
    const transcriptLabel=el('label','Verbatim transcript for this selected answer');const transcript=el('textarea');transcript.value=answer.transcript||'';transcript.oninput=()=>update('transcript',transcript.value);transcriptLabel.append(transcript);markRequired(transcript);box.append(transcriptLabel);
    if(edit.subtitles!==false){const label=el('label','Caption rows: start | end | 1–4 spoken words | optional keyword');const area=el('textarea');area.value=answer.captions||'';area.placeholder='Times are relative to speech start';area.oninput=()=>update('captions',area.value);label.append(area);markRequired(area);box.append(label);}
    }
    const frameLabel=el('label','Speaker position in source');const frame=el('select');for(const [value,name] of [[0,'Left'],[.5,'Centre'],[1,'Right']]){const o=el('option',name);o.value=value;frame.append(o);}frame.value=answer.focus??.5;frame.onchange=()=>update('focus',Number(frame.value));frameLabel.append(frame);box.append(frameLabel);
    const reviewCheck=check(box,'I checked the transcript, word boundaries, speaker role and caption timing',answer.reviewed===true,v=>answer.reviewed=v);reviewCheck.dataset.transcriptReview='1';reviewCheck.reviewTarget=answer;
    box.append(button('Move answer earlier',()=>{if(index>0)change(()=>{const [a]=edit.answers.splice(index,1);edit.answers.splice(index-1,0,a);},true);},'small'),button('Remove answer',()=>change(()=>edit.answers.splice(index,1),true),'small'));
    body.append(box);
  }
  body.append(button('Add selected answer',()=>{const source=selected().find(a=>a.kind==='video');if(!source)return toast('Add interview footage first.');change(()=>edit.answers.push({id:crypto.randomUUID(),key:source.key,question:edit.questions[0]?.id||'',in:0,out:Math.min(3,source.duration),role:'',name:'',company:'',transcript:'',captions:'',reviewed:false}),true);},'primary'));
  body.append(el('p','Answers render in question order. Each shot keeps its confirmed role/name card, source audio and 30 ms fades. Source framing is manual, not automatic face tracking.'));
}
function ratioInfo() {
  return RATIOS.find((r) => r.id === (project?.ratio || "9:16")) || RATIOS[0];
}
function previewSize() {
  const r = ratioInfo();
  const factor = 360 / Math.min(r.width, r.height);
  return [Math.round(r.width * factor), Math.round(r.height * factor)];
}
function ratioPicker(parent) {
  parent.append(el("h3", "Size & ratio"));
  const choices = el("div", undefined, "ratio-choices");
  RATIOS.forEach((r) => {
    const b = button(
      "",
      () => change(() => (project.ratio = r.id), true),
      "ratio-option" + (ratioInfo().id === r.id ? " selected" : ""),
    );
    b.setAttribute("aria-label", r.name + " " + r.id);
    b.setAttribute("aria-pressed", String(ratioInfo().id === r.id));
    const frame = el("span", undefined, "ratio-frame");
    frame.style.aspectRatio = r.width + "/" + r.height;
    append(b, frame, el("strong", r.id), el("small", r.name));
    choices.append(b);
  });
  parent.append(
    choices,
    el(
      "p",
      `${ratioInfo().width} × ${ratioInfo().height} pixels. Check the crop after switching.`,
      "ratio-caption",
    ),
  );
}
function asset(key) {
  return state.assets.find((a) => a.key === key);
}
function selected() {
  return (project?.media || [])
    .map((item) => ({ ...asset(item.key), ...item }))
    .filter((a) => a.kind === "image" || a.kind === "video");
}
function recipe() {
  return (
    catalog.templates.find((t) => t.id === project.template) ||
    catalog.templates[0]
  );
}
function compatible(t) {
  const media = selected();
  return (
    media.length &&
    media.every((a) => t.media.includes(a.kind)) &&
    t.modes.includes(project.mode)
  );
}
function snapshot() {
  history.push(JSON.stringify(project));
  if (history.length > 30) history.shift();
}
function change(update, rerender = false) {
  snapshot();
  update();
  scheduleSave();
  if (rerender) render();
  else syncPreview();
}
function scheduleSave() {
  requestTimeline();
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => save(false), 650);
}
async function save(notify = true) {
  if (!project || audition) return;
  const savedProject = structuredClone(project);
  try {
    await api("/api/projects", savedProject);
    state.projects[savedProject.id] = savedProject;
    if (notify) toast("Draft saved on this computer.");
  } catch (e) {
    toast(e.message);
  }
}
function applyTemplateLook(t) {
  const defaults = t.look_defaults || {};
  for (const field of [
    "font",
    "palette",
    "text_preset",
    "font_weight",
    "font_scale",
    "text_shadow",
  ])
    if (defaults[field] !== undefined) project[field] = defaults[field];
  if (
    !catalog.fonts.some((f) => f.id === project.font) &&
    !state.assets.some((a) => a.key === project.font)
  )
    project.font = catalog.fonts[0]?.id || "";
  project.custom_palette = null;
}
function styleChange(update, rerender = false) {
  change(() => {
    update();
    project.look_customized = true;
  }, rerender);
}
function fresh() {
  project = {
    id: crypto.randomUUID().replaceAll("-", ""),
    name: "Untitled video",
    mode: "mix",
    template: "class-recap",
    media: [],
    duration: 30,
    ratio: "9:16",
    palette: "midnight",
    font: catalog.fonts[0]?.id || "",
    logo: null,
    music: null,
    title: "",
    cta: "",
  };
  project.look_customized = false;
  applyTemplateLook(catalog.templates.find((t) => t.id === project.template));
  history = [];
  time = 0;
  selectedClip = 0;
}
const pageTrail = [];
let activePage = null;
function pageLocation() {
  return {screen, result: typeof resultId === "undefined" ? null : resultId,
    draft: typeof creation === "undefined" ? null : creation};
}
function go(next, {back = false} = {}) {
  if (uploadBusy) return toast("Wait for this upload batch to finish.");
  if (project && ["editor", "export"].includes(next) && !compatible(recipe())) {
    next = "templates";
    toast("Choose a template for your updated media.");
  }
  if (!back && activePage && next !== screen) {
    if (next === "home") pageTrail.length = 0;
    else {
      pageTrail.push(activePage);
      if (pageTrail.length > 30) pageTrail.shift();
    }
  }
  requestTimeline();
  playing = false;
  pauseSources();
  screen = next;
  render();
  if (window.brandStudioHost) document.body.scrollTo(0, 0);
  else window.scrollTo(0, 0);
}
function goBack() {
  if (uploadBusy) return toast("Wait for this upload batch to finish.");
  if (audition) return endTemplatePreview();
  if (screen === "home") return;
  const previous = pageTrail.pop();
  if (screen === "brand-profile") {
    if (profileOnboarding) rememberProfileOnboarding();
    if (typeof returnToCreation !== "undefined") returnToCreation = false;
  }
  if (previous) {
    if (typeof resultId !== "undefined") resultId = previous.result;
    if (typeof creation !== "undefined") creation = previous.draft;
  }
  go(previous?.screen || "home", {back: true});
}
function pageNavigation() {
  activePage = pageLocation();
  const nav = el("nav", undefined, "page-navigation");
  nav.setAttribute("aria-label", "Page navigation");
  const back = button("", goBack, "page-back");
  back.type = "button";
  const arrow = el("span", "←");
  arrow.setAttribute("aria-hidden", "true");
  append(back, arrow, el("span", "Back"));
  back.disabled = screen === "home";
  if (back.disabled) back.title = "You are on the home page";
  nav.append(back);
  return nav;
}

function newVideo(template) {
  fresh();
  if (template) {
    project.template = template.id;
    project.duration = template.duration;
    applyTemplateLook(template);
  }
  go("upload");
}
function heading(title, description) {
  const n = el("div", undefined, "page-head");
  append(n, el("h1", title), el("p", description));
  return n;
}
function steps() {
  const nav = el("nav", undefined, "steps");
  nav.setAttribute("aria-label", "Video creation steps");
  ["upload", "mode", "templates", "editor", "export"].forEach((key, i) => {
    const labels = [
      "Your media",
      "Choose a mode",
      "Pick a template",
      "Make it yours",
      "Export",
    ];
    const b = button(
      "",
      () => {
        if (key !== "upload" && !selected().length)
          return toast("Add a photo or clip first.");
        go(key);
      },
      key === screen ? "active" : "",
    );
    append(b, el("b", String(i + 1)), document.createTextNode(labels[i]));
    nav.append(b);
  });
  return nav;
}
function previewVisual(parent, label, index = 0) {
  const box = el("div", undefined, "card-preview");
  const sources = selected();
  const a = sources[index % sources.length];
  if (a) {
    const img = el("img");
    img.src = mediaURL(a.thumbnail || a.proxy || a.key);
    if (a.kind === "video") {
      const v = el("video");
      v.src = mediaURL(a.proxy || a.key);
      v.muted = true;
      v.loop = true;
      v.autoplay = true;
      v.playsInline = true;
      box.append(v);
    } else box.append(img);
  } else {
    const art = el("div", label, "demo-art");
    art.style.setProperty(
      "--swatch",
      ["#285c48", "#8b5e48", "#4a4977", "#305b6b", "#6f4a62", "#3b4e49"][
        index % 6
      ],
    );
    box.append(art);
  }
  box.append(el("span", label, "preview-label"));
  parent.append(box);
  return box;
}
function templateFeatures(t) {
  const transition = {
    cut: "Clean cuts",
    fade: "Smooth crossfades",
    slideleft: "Sliding transitions",
  }[t.transition.type];
  const effects = t.effects.map(
    (e) =>
      ({ zoom: "Slow push-in", warm: "Warm colour", mono: "Black & white" })[
        e
      ] || e,
  );
  return [transition, ...effects];
}
function renderedTemplatePreview(t) {
  const visual = el("div", undefined, "card-preview rendered-preview");
  const video = el("video");
  video.src = t.preview.video;
  video.poster = t.preview.poster;
  video.controls = true;
  video.muted = true;
  video.loop = true;
  video.playsInline = true;
  video.preload = "metadata";
  video.setAttribute("aria-label", t.name + " rendered template preview");
  const visibility = new IntersectionObserver(
    (entries) => {
      if (!video.isConnected) {
        video.pause();
        visibility.disconnect();
        return;
      }
      for (const entry of entries) {
        if (entry.isIntersecting) video.play().catch(() => {});
        else video.pause();
      }
    },
    { threshold: 0.25 },
  );
  visibility.observe(video);
  visual.append(
    video,
    el("span", "Rendered example · muted", "rendered-caption"),
  );
  return visual;
}
function templateCard(t, index, choose, mini = false) {
  const card = el(
    "article",
    undefined,
    "card" + (project?.template === t.id ? " selected" : ""),
  );
  let visual;
  if (t.preview) {
    visual = renderedTemplatePreview(t);
  } else {
    visual = button(
      "",
      () => startTemplatePreview(t, choose),
      "preview-trigger",
    );
    visual.setAttribute("aria-label", "Preview " + t.name);
    const box = previewVisual(visual, "▶ Preview template", index);
    box.classList.add("look-" + t.id);
  }
  const body = el("div", undefined, "card-body");
  append(body, el("h3", t.name), el("p", t.description));
  append(
    body,
    el("p", templateFeatures(t).join(" · "), "template-features"),
    el("span", t.duration + "s", "pill"),
    el("span", t.pace, "pill"),
  );
  const actions = el("div", undefined, "template-actions");
  append(
    actions,
    button(
      t.preview ? "Try on my media" : "Preview template",
      () => startTemplatePreview(t, choose),
      "small",
    ),
    button("Use template", () => choose(t), "small primary"),
  );
  body.append(actions);
  append(card, visual, body);
  return card;
}
function startTemplatePreview(t, choose) {
  if (audition) return;
  const own = selected().filter((a) => t.media.includes(a.kind));
  const pool = own.length
    ? own
    : state.assets.filter((a) => t.media.includes(a.kind) && !a.unavailable);
  if (!pool.length) {
    toast(
      "Add " +
        (t.media.length === 1
          ? t.media[0] === "video"
            ? "a clip"
            : "photos"
          : "photos or clips") +
        " to see this template on your media.",
    );
    choose(t);
    return;
  }
  clearTimeout(saveTimer);
  if (project) save(false);
  audition = {
    project,
    screen,
    time,
    tabName,
    selectedClip,
    compiledTimeline,
    compiledSignature,
    choose,
    template: t,
  };
  pauseSources();
  project = {
    id: "template-audition",
    name: t.name + " preview",
    mode: "mix",
    template: t.id,
    media: pool.slice(0, 40).map((a, i) => ({
      id: a.id || "preview-" + i,
      key: a.key,
      in: a.in || 0,
      out: a.out || a.duration,
      caption: a.caption || "",
    })),
    duration: t.duration,
    ratio: audition.project?.ratio || "9:16",
    brand:structuredClone(audition.project?.brand||{}),caption_font:audition.project?.caption_font,caption_highlight:audition.project?.caption_highlight,
    custom_palette: audition.project?.custom_palette || null,
    font_scale: audition.project?.font_scale || 1,
    font_weight: audition.project?.font_weight || 400,
    text_preset: audition.project?.text_preset || "label",
    text_shadow: audition.project?.text_shadow !== false,
    logo_size: audition.project?.logo_size || 0.16,
    logo_opacity: audition.project?.logo_opacity || 1,
    logo_corner: audition.project?.logo_corner || "top-right",
    logo_remove_background: audition.project?.logo_remove_background !== false,
    palette: audition.project?.palette || "midnight",
    font: audition.project?.font || catalog.fonts[0]?.id,
    logo: audition.project?.logo || null,
    music: null,
    title: audition.project?.title || "",
    cta: audition.project?.cta || "",
  };
  compiledTimeline = null;
  compiledSignature = "";
  screen = "template-preview";
  time = 0;
  playing = true;
  lastTick = performance.now();
  requestTimeline();
  render();
  if (window.brandStudioHost) document.body.scrollTo(0, 0);
  else window.scrollTo(0, 0);
}
function endTemplatePreview(apply = false) {
  if (!audition) return;
  pauseSources();
  const previous = audition;
  const previewMedia = structuredClone(project.media);
  const previewRatio = project.ratio || "9:16";
  ({
    project,
    screen,
    time,
    tabName,
    selectedClip,
    compiledTimeline,
    compiledSignature,
  } = previous);
  audition = null;
  activePage = pageLocation();
  playing = false;
  if (apply) {
    previous.choose(previous.template);
    if (previous.screen === "home") {
      project.media = previewMedia;
      project.ratio = previewRatio;
      go("editor");
      playing = true;
      lastTick = performance.now();
      if ($("play")) $("play").textContent = "Pause";
      scheduleSave();
    }
  } else render();
}
function templatePreviewScreen() {
  const t = audition.template;

  app.append(
    heading(
      "Preview: " + t.name,
      "Playing on " +
        selected().length +
        " of your media items. This preview does not change your project.",
    ),
  );
  const shell = el("div", undefined, "editor-shell");
  shell.append(stage());
  const panel = el("aside", undefined, "export-fields");
  append(panel, el("h2", "What this template changes"), el("p", t.description));
  const list = el("ul", undefined, "feature-list");
  templateFeatures(t).forEach((f) => list.append(el("li", f)));
  list.append(
    el("li", t.duration + "-second suggested length · " + t.pace + " pacing"),
  );
  panel.append(list);
  if (selected().length > 1)
    panel.append(
      button("Jump to next transition", () => {
        const clips = timeline();
        const next = clips.find((c) => c.start > time + 0.25) || clips[1];
        time = next.start + next.overlap / 2;
        syncPreview();
      }),
    );
  else
    panel.append(
      el(
        "p",
        "Add two or more photos or clips to see transitions between them.",
      ),
    );
  panel.append(
    el(
      "p",
      "Silent preview. Your selected music is kept when you apply the template.",
    ),
  );
  if (t.id === "photo-dump-beat")
    panel.append(
      el(
        "p",
        "Evenly timed cuts in this phase; automatic beat detection is not available yet.",
      ),
    );
  if (t.id === "promo-countdown")
    panel.append(
      el(
        "p",
        "This version adds slides and push-ins. Automatic countdown numbers are not available yet.",
      ),
    );
  append(
    panel,
    button("Use this template", () => endTemplatePreview(true), "primary"),
    button("Cancel preview", () => endTemplatePreview()),
  );
  shell.append(panel);
  app.append(shell);
  syncPreview();
}
function advancedHome() {
  app.append(heading("Advanced edit", "Open a saved project or start a manual edit."));

  const advanced = el("details", undefined, "advanced-editor");
  advanced.open = true;
  advanced.append(el("summary", "Manual editor layouts"));
  const layouts = el("div", undefined, "template-grid");
  catalog.templates.forEach((t, i) => layouts.append(templateCard(t, i, newVideo)));
  append(advanced, button("New video", () => newVideo(), "primary"), layouts);
  app.append(advanced);
  recentProjects();
}

function recentProjects() {
  app.append(el("h2", "Recent projects", "section-head"));
  const recents = Object.values(state.projects || {}).reverse();
  const recent = el("div", undefined, "recent-grid");
  if (!recents.length)
    recent.append(el("p", "Your saved projects will appear here."));
  for (const p of recents) {
    const c = el("div", undefined, "card recent");
    append(
      c,
      el("h3", p.name || "Untitled video"),
      el("small", `${p.media?.length || 0} media · ${p.duration || 30}s`),
      button("Open project", () => {
        project = structuredClone(p);
        history = [];
        time = 0;
        go("editor");
      }),
    );
    recent.append(c);
  }
  app.append(recent);
  const earlier = state.jobs.filter((j) => !j.timeline && j.result);
  if (earlier.length) {
    const details = el("details");
    details.append(el("summary", "Earlier previews (" + earlier.length + ")"));
    for (const j of earlier.slice().reverse()) {
      const row = el("div", undefined, "job");
      const a = el(
        "a",
        (j.plan?.project_id || "Preview") +
          " · v" +
          (j.plan?.version || 1) +
          " · Download",
      );
      a.href = mediaURL(j.result.video_key);
      a.download = "earlier-preview.mp4";
      row.append(a);
      details.append(row);
    }
    app.append(details);
  }
}
function mediaGrid(parent, items, library = false) {
  const grid = el("div", undefined, "media-grid");
  items.forEach((a, index) => {
    const card = el("div", undefined, "media-card");
    const img = el("img");
    img.src = mediaURL(a.thumbnail || a.proxy || a.key);
    img.alt = a.name;
    card.append(img);
    const body = el("div", undefined, "body");
    append(
      body,
      el("div", a.name, "name"),
      el(
        "small",
        a.kind === "video" ? `Clip · ${Math.round(a.duration || 0)}s` : "Photo",
      ),
    );
    const controls = el("div", undefined, "actions");
    if (library) {
      controls.append(button("Add", () => addMedia(a), "small"));
    } else {
      controls.append(
        button("←", () => move(index, -1), "small"),
        button("→", () => move(index, 1), "small"),
        button(
          "Remove",
          () =>
            change(() => {
              project.media.splice(index, 1);
            }, true),
          "small",
        ),
      );
    }
    append(body, controls);
    append(card, body);
    grid.append(card);
  });
  parent.append(grid);
}
function addMedia(a) {
  change(
    () =>
      project.media.push({
        id: crypto.randomUUID(),
        key: a.key,
        in: 0,
        out: a.duration || undefined,
        caption: "",
      }),
    true,
  );
}
function move(i, d) {
  if (i + d < 0 || i + d >= project.media.length) return;
  change(() => {
    const [item] = project.media.splice(i, 1);
    project.media.splice(i + d, 0, item);
  }, true);
}
function uploadScreen() {
  app.append(
    heading(
      "What story are you bringing?",
      "Add photos, clips, or a little of both. We’ll handle the first cut.",
    ),
  );
  const drop = el("div", undefined, "dropzone");
  append(
    drop,
    el("div", "↑", "drop-icon"),
    el("h2", "Drop your media here"),
    el(
      "p",
      "Up to 40 photos or clips per project · JPG, PNG, WebP, MP4 or MOV · 100 MB each",
    ),
    button("Choose photos & clips", () => $("media-upload").click(), "primary"),
  );
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    upload(e.dataTransfer.files, "media");
  };
  app.append(drop);
  const media = selected();
  if (media.length) {
    app.append(
      el(
        "h3",
        `${media.filter((a) => a.kind === "image").length} photos · ${media.filter((a) => a.kind === "video").length} clips`,
      ),
    );
    mediaGrid(app, media);
  }
  const library = state.assets.filter(
    (a) =>
      ["image", "video"].includes(a.kind) &&
      !project.media.some((m) => m.key === a.key),
  );
  if (library.length) {
    app.append(el("h3", "Already on this computer", "section-head"));
    mediaGrid(app, library, true);
  }
  const footer = el("div", undefined, "footer-actions");
  append(
    footer,
    el("small", "Originals stay on your computer."),
    button(
      "Choose a mode →",
      () => {
        if (!selected().length) return toast("Add at least one photo or clip.");
        go("mode");
      },
      "primary",
    ),
  );
  app.append(footer);
}
function modeScreen() {
  app.append(
    heading(
      "What would you like to make?",
      "Start with a direction. Your media stays with you if you change your mind.",
    ),
  );
  const grid = el("div", undefined, "mode-grid");
  const hasVideo = selected().some((a) => a.kind === "video");
  catalog.modes
    .filter((m) => m.id === "interview" ? selected().every(a=>a.kind==="video")&&new Set(selected().map(a=>a.key)).size>=2 : m.id !== "soft" || hasVideo)
    .forEach((m, i) => {
      const c = button(
        "",
        () =>
          change(() => {
            project.mode = m.id;
            if(m.id==="interview"){project.duration=60;tabName="interview";project.interview||={questions:[],answers:[],subtitles:true,show_names:false};}
            if (!compatible(recipe())) {
              const next = catalog.templates.find(compatible);
              if (next) project.template = next.id;
            }
            go("templates");
          }),
        "card",
      );
      previewVisual(c, m.name, i);
      const body = el("div", undefined, "card-body");
      append(body, el("h3", m.name), el("p", m.description));
      c.append(body);
      grid.append(c);
    });
  app.append(
    grid,
    el(
      "p",
      "Music comes from your uploads. Automatic beat detection arrives in a later phase.",
    ),
  );
}
function chooseTemplate(t) {
  change(() => {
    project.template = t.id;
    if (project.look_customized === false) applyTemplateLook(t);
  }, false);
  if (project.mode === "interview") tabName="interview";
  else if (project.mode !== "mix" && !project.music) tabName = "music";
  time = 0;
  go("editor");
  playing = true;
  lastTick = performance.now();
  if ($("play")) $("play").textContent = "Pause";
}
function gallery(parent, mini = false) {
  const grid = el("div", undefined, mini ? "template-mini" : "template-grid");
  catalog.templates
    .filter(compatible)
    .forEach((t, i) => grid.append(templateCard(t, i, chooseTemplate, mini)));
  if (!grid.children.length)
    grid.append(
      el(
        "p",
        "No template fits this media mix. Change mode or add different media.",
      ),
    );
  parent.append(grid);
}
function templateScreen() {
  app.append(
    heading(
      "Choose the feeling.",
      "Every template uses your own media. Swap looks any time.",
    ),
  );
  const filters = el("div", undefined, "actions");
  let pace = "all",
    mood = "all";
  const area = el("div");
  const redraw = () => {
    area.replaceChildren();
    const grid = el("div", undefined, "template-grid");
    catalog.templates
      .filter(
        (t) =>
          compatible(t) &&
          (pace === "all" || t.pace === pace) &&
          (mood === "all" || t.music_mood === mood),
      )
      .forEach((t, i) =>
        grid.append(
          templateCard(t, i, (t) => {
            project.duration = t.duration;
            chooseTemplate(t);
          }),
        ),
      );
    area.append(grid);
  };
  for (const value of ["all", "fast", "normal", "relaxed"])
    filters.append(
      button(
        value === "all" ? "All paces" : value,
        () => {
          pace = value;
          redraw();
        },
        "small",
      ),
    );
  const moods = el("select");
  moods.setAttribute("aria-label", "Filter by music mood");
  for (const value of [
    "all",
    ...new Set(catalog.templates.map((t) => t.music_mood)),
  ]) {
    const o = el("option", value === "all" ? "All moods" : value);
    o.value = value;
    moods.append(o);
  }
  moods.onchange = () => {
    mood = moods.value;
    redraw();
  };
  filters.append(moods);
  app.append(
    filters,
    el(
      "p",
      selected().length +
        " media ready. Select a template to preview your story.",
    ),
    area,
  );
  redraw();
}
function makeInput(parent, label, value, oninput, type = "text") {
  const wrap = el("label", label);
  const input = el("input");
  input.type = type;
  if (type === "range") input.step = "any";
  input.value = value ?? "";
  input.oninput = () => {
    oninput(type === "number" ? Number(input.value) : input.value);
  };
  wrap.append(input);
  parent.append(wrap);
  return input;
}
function editor() {
  const head = el("div", undefined, "section-head");
  append(
    head,
    el("h2", project.name),
    append(
      el("div", undefined, "actions"),
      button("Undo", () => {
        if (history.length) {
          project = JSON.parse(history.pop());
          scheduleSave();
          render();
        }
      }),
      button("Export video →", () => go("export"), "primary"),
    ),
  );
  app.append(head);
  const shell = el("div", undefined, "editor-shell");
  const left = el("div");
  left.append(stage());
  left.append(
    el(
      "p",
      recipe().name + ": " + templateFeatures(recipe()).join(" · "),
      "active-template-note",
    ),
  );
  const tl = el("div", undefined, "timeline");
  append(
    tl,
    el("h3", "Your story"),
    el(
      "small",
      recipe().name +
        " · " +
        project.duration +
        " seconds · Tap a scene to preview",
    ),
  );
  const strip = el("div", undefined, "timeline-strip");
  (project.mode==="interview"?timeline():selected()).forEach((a, i) => {
    const clip = button(
      "",
      () => {
        selectedClip = i;
        time = timeline()[i].start;
        syncPreview();
        if (tabName === "media") render();
      },
      "timeline-clip" + (i === selectedClip ? " active" : ""),
    );
    const img = el("img");
    if(a.kind!=="card")img.src = mediaURL(a.thumbnail || a.proxy || a.key);
    append(clip, img, el("span", a.kind==="card"?"Title card":project.mode==="interview"?`Answer ${i + 1}`:`Scene ${i + 1}`));
    strip.append(clip);
  });
  tl.append(strip);
  left.append(tl);
  shell.append(left);
  const panel = el("aside", undefined, "panel");
  const tabs = el("div", undefined, "tabs");
  for (const name of (project.mode==="interview"?["interview","transcription","media","templates","text","music","style"]:["media","templates","transcription","text","music","style"]))
    tabs.append(
      button(
        name[0].toUpperCase() + name.slice(1),
        () => {
          tabName = name;
          render();
        },
        tabName === name ? "active" : "",
      ),
    );
  panel.append(tabs);
  const body = el("div", undefined, "panel-body");
  panelContent(body);
  panel.append(body);
  shell.append(panel);
  app.append(shell);
  syncPreview();
}
function panelContent(body) {
  if(tabName==="transcription"){transcriptPanel(body);return;}
  if(tabName==="interview"){interviewControls(body);return;}
  if (tabName === "templates") {
    append(
      body,
      el("h3", "Try another look"),
      el("p", "Your media, text and trims stay in place."),
    );
    gallery(body, true);
    return;
  }
  if (tabName === "text") {
    append(
      body,
      el("h3", "A few words, in your voice"),
      el("p", "Leave text blank for a media-only edit."),
    );
    makeInput(body, "Opening title", project.title, (v) =>
      change(() => (project.title = v)),
    );
    makeInput(body, "Call to action / end text", project.cta, (v) =>
      change(() => (project.cta = v)),
    );
    makeInput(body, "Video name", project.name, (v) =>
      change(() => (project.name = v)),
    );
    const item = project.media[selectedClip];
    if (item && project.mode!=="interview")
      makeInput(
        body,
        "Scene " + (selectedClip + 1) + " caption",
        item.caption,
        (v) => change(() => (item.caption = v)),
      );
    return;
  }
  if (tabName === "music") {
    append(
      body,
      el("h3", "Set the soundtrack"),
      el(
        "p",
        project.mode === "soft"
          ? "Your original voices stay. Music gently dips under speech."
          : "Choose your own track. We never add unlicensed library music.",
      ),
    );
    body.append(button("Upload music", () => $("music-upload").click()));
    body.append(
      button(
        "No music",
        () =>
          change(() => {
            project.music = null;
            project.mode = "mix";
          }, true),
        "quiet",
      ),
    );
    state.assets
      .filter((a) => a.kind === "audio")
      .forEach((a) => {
        body.append(
          button(
            (project.music === a.key ? "✓ " : "") + a.name,
            () => change(() => (project.music = a.key), true),
            "font-card",
          ),
        );
      });
    body.append(
      el(
        "p",
        "With song uses evenly timed cuts in this phase. Automatic beat detection is coming later.",
      ),
    );
    return;
  }
  if (tabName === "media") {
    append(
      body,
      el("h3", "Keep the moments you love"),
      el(
        "p",
        "Template pacing fills the full video. Short clips hold their last frame.",
      ),
    );
    body.append(button("Add or reorder media", () => go("upload")));
    const item = project.media[selectedClip],
      a = item && asset(item.key);
    if (a) {
      body.append(el("h3", "Scene " + (selectedClip + 1), "section-head"));
      if (a.kind === "video") {
        const start = makeInput(
          body,
          "Start of chosen section",
          item.in || 0,
          (v) =>
            change(
              () =>
                (item.in = Math.max(
                  0,
                  Math.min(v, (item.out || a.duration) - 0.1),
                )),
            ),
          "range",
        );
        start.min = 0;
        start.max = a.duration;
        start.step = 0.1;
        const end = makeInput(
          body,
          "End of chosen section",
          item.out || a.duration,
          (v) =>
            change(
              () =>
                (item.out = Math.max(
                  (item.in || 0) + 0.1,
                  Math.min(v, a.duration),
                )),
            ),
          "range",
        );
        end.min = 0;
        end.max = a.duration;
        end.step = 0.1;
        body.append(
          el(
            "small",
            "Drag to choose the source section. The template controls its time in the story.",
          ),
        );
      }
      body.append(
        button("Move earlier", () => move(selectedClip, -1)),
        button("Move later", () => move(selectedClip, 1)),
      );
    }
    return;
  }
  append(
    body,
    el("h3", "Make it feel like you"),
    el("p", "One tap changes the look, not your story."),
  );
  const styleRoot = body;
  const styleGroups = { theme: el("div"), type: el("div"), logo: el("div") };
  const styleTabs = el("div", undefined, "style-sections");
  for (const [key, name] of [
    ["theme", "Themes"],
    ["type", "Typography"],
    ["logo", "Logo"],
  ])
    styleTabs.append(
      button(
        name,
        () => {
          styleSection = key;
          render();
        },
        styleSection === key ? "primary small" : "small",
      ),
    );
  styleRoot.append(styleTabs);
  body = styleGroups.theme;
  brandControls(body);
  body.append(el("h3", "Colour theme"));
  const palettes = el("div", undefined, "palette-grid");
  catalog.palettes.forEach((p) => {
    const b = button(
      "",
      () =>
        styleChange(() => {
          project.palette = p.id;
          project.custom_palette = null;
        }, true),
      "palette" + (project.palette === p.id ? " selected" : ""),
    );
    b.title = p.name;
    b.setAttribute("aria-label", p.name + " colour theme");
    const sw = el("span", undefined, "swatches");
    for (const c of [p.background, p.text, p.accent]) {
      const i = el("i");
      i.style.background = c;
      sw.append(i);
    }
    const sample = el("span", "Your story", "theme-text-sample");
    sample.style.background = p.background;
    sample.style.color = p.text;
    sample.style.borderBottom = "3px solid " + p.accent;
    append(b, sw, el("strong", p.name), sample);
    palettes.append(b);
  });
  body.append(palettes);
  const custom = el("div", undefined, "custom-colours");
  for (const [field, name] of [
    ["background", "Panel"],
    ["text", "Text"],
    ["accent", "Accent"],
  ]) {
    makeInput(
      custom,
      name,
      currentPalette()[field],
      (value) =>
        styleChange(() => {
          const p = currentPalette();
          project.custom_palette = {
            background: p.background,
            text: p.text,
            accent: p.accent,
            [field]: value,
          };
        }),
      "color",
    );
  }
  body.append(
    custom,
    button(
      "Reset theme colours",
      () => styleChange(() => (project.custom_palette = null), true),
      "quiet small",
    ),
  );
  body = styleGroups.type;
  textStyleControls(body);
  body.append(el("h3", "Font", "section-head"));

  const fontChoices = [
    ...catalog.fonts,
    ...state.assets
      .filter((a) => a.kind === "font")
      .map((a) => ({ id: a.key, name: a.name })),
  ];
  fontChoices.forEach((f) => {
    loadFont(f.id);
    const b = button(
      "",
      () => styleChange(() => (project.font = f.id), true),
      "font-card" + (project.font === f.id ? " selected" : ""),
    );
    b.style.fontFamily = fontFamily(f.id);
    append(b, el("strong", "Make a little magic."), el("small", f.name));
    body.append(b);
  });
  body.append(
    button("Upload your font", () => $("font-upload").click(), "small"),
  );
  body = styleGroups.logo;
  body.append(
    el("h3", "Logo", "section-head"),
    button("Upload a logo", () => $("logo-upload").click(), "small"),
    button("No logo", () => change(() => (project.logo = null), true), "quiet"),
  );
  const cleanLabel = el("label", undefined, "check");
  const clean = el("input");
  clean.type = "checkbox";
  clean.checked = project.logo_remove_background !== false;
  clean.onchange = () =>
    change(() => (project.logo_remove_background = clean.checked), true);
  append(cleanLabel, clean, el("span", "Remove logo background automatically"));
  body.append(cleanLabel);
  body.append(
    el(
      "p",
      "Removes a solid outer background and keeps the original artwork. Transparent areas and enclosed white details are preserved.",
      "muted-note",
    ),
  );
  state.assets
    .filter((a) => a.kind === "logo")
    .forEach((a) => {
      const b = button(
        "",
        () => change(() => (project.logo = a.key), true),
        "logo-choice" + (project.logo === a.key ? " selected" : ""),
      );
      const img = el("img");
      img.src = mediaURL(
        project.logo_remove_background !== false && a.transparent_key
          ? a.transparent_key
          : a.key,
      );
      img.alt = a.name;
      append(b, img, el("span", a.name));
      if (a.background_cleanup === "kept-original")
        b.append(
          el("small", "No clear outer background found; original kept."),
        );
      body.append(b);
    });
  if (project.logo) {
    const size = makeInput(
      body,
      "Logo size",
      project.logo_size || 0.16,
      (v) => change(() => (project.logo_size = Number(v))),
      "range",
    );
    size.min = 0.08;
    size.max = 0.3;
    size.step = 0.01;
    const opacity = makeInput(
      body,
      "Logo opacity",
      project.logo_opacity || 1,
      (v) => change(() => (project.logo_opacity = Number(v))),
      "range",
    );
    opacity.min = 0.2;
    opacity.max = 1;
    opacity.step = 0.05;
    const corners = el("div", undefined, "logo-corners");
    for (const corner of [
      "top-left",
      "top-right",
      "bottom-left",
      "bottom-right",
    ])
      corners.append(
        button(
          corner.replace("-", " "),
          () => change(() => (project.logo_corner = corner), true),
          (project.logo_corner || "top-right") === corner
            ? "primary small"
            : "small",
        ),
      );
    body.append(corners);
  }
  styleRoot.append(styleGroups[styleSection]);
  body = styleRoot;
  body.append(el("h3", "Length", "section-head"));
  const row = el("div", undefined, "actions");
  for (const sec of (project.mode==="interview"?[45,60,90]:[15,30,60]))
    row.append(
      button(
        sec + " sec",
        () => change(() => (project.duration = sec), true),
        project.duration === sec ? "primary small" : "small",
      ),
    );
  body.append(row);
  ratioPicker(body);
}
function requestTimeline() {
  clearTimeout(timelineTimer);
  timelineTimer = setTimeout(async () => {
    if (!project?.media.length) return;
    const sig = JSON.stringify(project);
    try {
      const result = await api("/api/timeline", project);
      if (sig === JSON.stringify(project)) {
        compiledTimeline = result;
        compiledSignature = sig;
        if($("interview-status"))$("interview-status").textContent="Preview compiled: "+result.duration.toFixed(1)+" seconds. Review every answer before export.";
        syncPreview();
      }
    } catch (e) {
      if($("interview-status"))$("interview-status").textContent="Interview preview needs attention: "+e.message;
    }
  }, 100);
}
function timeline() {
  if (compiledTimeline && compiledSignature === JSON.stringify(project)) {
    const tracks = compiledTimeline.tracks;
    return [...tracks.video, ...tracks.image]
      .sort((a, b) => a.start - b.start)
      .map((c) => ({ ...asset(c.key), ...c, overlap: c.transition.seconds }));
  }
  if (!project?.media.length) return [];
  const count = project.media.length;
  const overlap =
    count > 1
      ? Math.min(recipe().transition.seconds, project.duration / count / 4)
      : 0;
  const duration = (project.duration + overlap * (count - 1)) / count;
  return selected().map((a, i) => ({
    ...a,
    start: i * (duration - overlap),
    duration,
    overlap: i ? overlap : 0,
  }));
}
function stage() {
  const stage = el("div", undefined, "stage");
  const canvas = el("canvas");
  canvas.id = "preview";
  [canvas.width, canvas.height] = previewSize();
  canvas.style.aspectRatio = canvas.width + "/" + canvas.height;
  canvas.setAttribute("aria-label", "Live preview of your timeline");
  stage.append(canvas);
  const controls = el("div", undefined, "player-controls");
  const play = button(playing ? "Pause" : "Play", () => {
    playing = !playing;
    if (playing) lastTick = performance.now();
    else pauseSources();
    play.textContent = playing ? "Pause" : "Play";
  });
  play.id = "play";
  const range = el("input");
  range.type = "range";
  range.min = 0;
  range.max = project.duration;
  range.step = 0.05;
  range.value = time;
  range.setAttribute("aria-label", "Preview position");
  range.oninput = () => {
    time = Number(range.value);
    syncPreview();
  };
  range.id = "scrub";
  const stamp = el("span", `${time.toFixed(1)} / ${project.duration}s`, "time");
  stamp.id = "stamp";
  append(controls, play, range, stamp);
  append(
    stage,
    controls,
    el(
      "small",
      "Live layout preview · Export renders the full-quality timeline.",
    ),
  );
  return stage;
}
function fontFamily(id) {
  return "editor-" + id.replace(/[^a-zA-Z0-9]/g, "");
}
function loadFont(id) {
  if (fontCache.has(id)) return;
  fontCache.add(id);
  const url = catalog.fonts.some((f) => f.id === id)
    ? (window.brandStudioHost ? window.brandStudioHost.fontURL(id) : "/fonts/" + id)
    : mediaURL(id);
  const face = new FontFace(fontFamily(id), `url("${url}")`);
  face
    .load()
    .then((f) => {
      document.fonts.add(f);
      syncPreview();
    })
    .catch(() => {
      fontCache.delete(id);
    });
}
function source(a) {
  const key =
    a.kind === "logo" &&
    project.logo_remove_background !== false &&
    a.transparent_key
      ? a.transparent_key
      : a.key;
  if (cache.has(key)) return cache.get(key);
  let n;
  if (a.kind === "video") {
    n = document.createElement("video");
    n.src = mediaURL(a.proxy || a.key);
    n.playsInline = true;
    n.preload = "auto";
    n.muted = true;
    n.onloadeddata = syncPreview;
  } else {
    n = new Image();
    n.src = mediaURL(a.kind === "logo" ? key : a.proxy || a.key);
    n.onload = syncPreview;
  }
  cache.set(key, n);
  return n;
}
function pauseSources() {
  for (const n of cache.values()) if (n instanceof HTMLVideoElement) n.pause();
  if (musicPlayer) musicPlayer.pause();
}
function drawSource(ctx, a, local, alpha = 1, offset = 0) {
  if(a.kind==="card")return;
  const [W, H] = previewSize();
  const n = source(a);
  if (n instanceof HTMLVideoElement) {
    const desired = Math.min(
      (a.in || 0) + local,
      (a.out || a.duration || local) - 0.04,
    );
    if (Math.abs(n.currentTime - desired) > 0.25)
      n.currentTime = Math.max(0, desired);
    n.muted =
      Boolean(audition) || !playing || project.mode === "song" || !a.audio;
    if (playing && local < (a.out || a.duration) - (a.in || 0))
      n.play().catch(() => {});
    else n.pause();
    if (n.readyState < 2) return;
  } else if (!n.complete || !n.naturalWidth) return;
  const w = n.videoWidth || n.naturalWidth,
    h = n.videoHeight || n.naturalHeight;
  const zoom = recipe().effects.includes("zoom")
    ? 1 + 0.08 * Math.min(1, local / a.duration)
    : 1;
  const scale = Math.max(W / w, H / h) * zoom;
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.filter = recipe().effects.includes("mono")
    ? "grayscale(1)"
    : recipe().effects.includes("warm")
      ? "sepia(.13)"
      : "none";
  ctx.drawImage(
    n,
    (W - w * scale) * (a.focus_x??.5) + offset,
    (H - h * scale) * (a.focus_y??.5),
    w * scale,
    h * scale,
  );
  ctx.restore();
}
function drawWords(ctx, text, y, palette, options={}) {
  if (!text) return;
  const [W, H] = previewSize();
  let size = Math.max(
    10,
    Math.floor(Math.min(W * 0.065, H * 0.045) * (options.font_scale??project.font_scale??1)),
  );
  let lines;
  const weight = options.font_weight??project.font_weight??400;
  while (true) {
    ctx.font = `${weight} ${size}px "${fontFamily(options.font||project.font)}",sans-serif`;
    lines = [];
    let line = "";
    for (const char of text) {
      if (line && ctx.measureText(line + char).width > W * 0.8) {
        lines.push(line);
        line = "";
      }
      line += char;
    }
    if (line) lines.push(line);
    if (
      (lines.length <= 4 && lines.length * size * 1.4 <= H * 0.22) ||
      size <= 10
    )
      break;
    size--;
  }
  ctx.save();
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const preset = options.text_preset||project.text_preset||"label",
    pad = size * 0.45,
    lineHeight = size * 1.4;
  const widest = Math.min(
    W * 0.9,
    Math.max(...lines.map((line) => ctx.measureText(line).width)) + pad * 2,
  );
  let x = (W - widest) / 2;
  if (preset === "label" || preset === "lower-third") {
    const boxWidth = preset === "lower-third" ? W * 0.84 : widest;
    if (preset === "lower-third") x = W * 0.08;
    ctx.fillStyle = palette.background;
    ctx.beginPath();
    ctx.roundRect(
      x,
      y - pad / 2,
      boxWidth,
      lines.length * lineHeight + pad,
      preset === "label" ? size * 0.28 : size * 0.18,
    );
    ctx.fill();
    ctx.fillStyle = palette.accent;
    if (preset === "lower-third")
      ctx.fillRect(
        x,
        y - pad / 2,
        Math.max(3, W * 0.012),
        lines.length * lineHeight + pad,
      );
    else
      ctx.fillRect(
        x + pad,
        y - pad / 2,
        boxWidth - pad * 2,
        Math.max(2, size * 0.08),
      );
  }
  if (project.text_shadow !== false && ["clean", "outline"].includes(preset)) {
    ctx.shadowColor = "#0009";
    ctx.shadowBlur = Math.max(1, size * 0.08);
    ctx.shadowOffsetX = size * 0.06;
    ctx.shadowOffsetY = size * 0.08;
  }
  for (const [i, line] of lines.entries()) {
    if (preset === "outline") {
      ctx.strokeStyle = palette.background;
      ctx.lineWidth = Math.max(2, size * 0.18);
      ctx.lineJoin = "round";
      ctx.strokeText(line, W / 2, y + i * lineHeight);
    }
    ctx.fillStyle = palette.text;
    ctx.fillText(line, W / 2, y + i * lineHeight);
    if(options.highlight){const matches=[...line.matchAll(/\w+/gu)];for(const match of matches)if(match[0].toLowerCase()===options.highlight.toLowerCase()){
      const left=W/2-ctx.measureText(line).width/2+ctx.measureText(line.slice(0,match.index)).width;ctx.save();ctx.textAlign='left';ctx.fillStyle=project.caption_highlight||palette.accent;ctx.fillText(match[0],left,y+i*lineHeight);ctx.restore();
    }}
  }
  ctx.restore();
}
function syncPreview() {
  const canvas = $("preview");
  if (!canvas || !project) return;
  const previewDuration=project.mode==="interview"&&compiledSignature===JSON.stringify(project)?compiledTimeline.duration:project.duration;
  time = Math.max(0, Math.min(time, previewDuration - 0.001));
  loadFont(project.font);
  const [W, H] = previewSize();
  const ctx = canvas.getContext("2d");
  const palette = currentPalette();
  ctx.fillStyle = palette.background;
  ctx.fillRect(0, 0, W, H);
  const clips = timeline();
  let active = clips.filter(
    (a) => time >= a.start && time < a.start + a.duration,
  );
  if (!active.length && clips.length) active = [clips.at(-1)];
  const activeKeys = new Set(active.map((a) => a.key));
  for (const [key, n] of cache)
    if (n instanceof HTMLVideoElement && !activeKeys.has(key)) n.pause();
  active.forEach((a, i) => {
    const progress =
      i > 0 && a.overlap ? Math.min(1, (time - a.start) / a.overlap) : 1;
    const slide = recipe().transition.type === "slideleft" && i > 0;
    drawSource(
      ctx,
      a,
      Math.max(0, time - a.start),
      slide ? 1 : progress,
      slide ? W * (1 - progress) : 0,
    );
  });
  if(project.mode!=='interview'&&compiledTimeline&&compiledSignature===JSON.stringify(project)){
    for(const overlay of compiledTimeline.tracks.text.filter(o=>o.position==='timed-caption')){if(time>=overlay.start&&time<overlay.end){loadFont(project.caption_font||project.font);drawWords(ctx,overlay.text,H*.7,{...palette,text:'#ffffff',background:'#111111'},{font:project.caption_font||project.font,text_preset:'outline',font_weight:700});}}
  }
  const corner = project.logo_corner || "top-right";
  const captionY =
    project.logo && corner.startsWith("bottom") ? H * 0.58 : H * 0.7;
  const titleY = project.logo && corner.startsWith("top") ? H * 0.24 : H * 0.15;
  const effectiveDuration=project.mode==='interview'&&compiledSignature===JSON.stringify(project)?compiledTimeline.duration:project.duration;
  if(project.mode==='interview'&&compiledSignature===JSON.stringify(project)){
    const captionFont=project.caption_font||project.font;loadFont(captionFont);
    for(const overlay of compiledTimeline.tracks.text){if(time<overlay.start||time>=overlay.end)continue;
      const pos=overlay.position;const y={question:H*.24,speaker:H*.82,caption:H*.63,poster:H*.35,endcard:H*.35,footer:H*.88}[pos]??captionY;
      const speech=['caption','question','speaker'].includes(pos);
      const paletteForText=speech?{...palette,text:'#ffffff',background:'#111111'}:palette;
      drawWords(ctx,overlay.text,y,paletteForText,speech?{font:captionFont,text_preset:pos==='speaker'?'lower-third':'outline',font_weight:700,font_scale:(project.font_scale||1)*(pos==='speaker'?.65:pos==='question'?.85:1.05),highlight:overlay.highlight}:pos==='footer'?{font_scale:.65}:{});
    }
  }else{
    if(active[0]?.caption)drawWords(ctx,active[0].caption,captionY,palette);
    if(time<3)drawWords(ctx,project.title,titleY,palette);
    if(time>=project.duration-3){drawWords(ctx,project.cta,captionY,palette);if(project.brand?.website)drawWords(ctx,project.brand.website,H*.88,palette,{font_scale:.65});}
  }
  if (project.logo) {
    const a = asset(project.logo);
    if (a) {
      const logo = source(a);
      if (logo.complete && logo.naturalWidth) {
        const scale = Math.min(
          (W * (project.logo_size || 0.16)) / logo.naturalWidth,
          (H * 0.16) / logo.naturalHeight,
        );
        const w = logo.naturalWidth * scale,
          h = logo.naturalHeight * scale;
        const x = corner.endsWith("left") ? W / 18 : W - w - W / 18,
          y = corner.startsWith("top") ? H / 24 : H - h - H / 24;
        ctx.save();
        ctx.globalAlpha = project.logo_opacity || 1;
        ctx.drawImage(logo, x, y, w, h);
        ctx.restore();
      }
    }
  }
  ctx.fillStyle = palette.accent;
  ctx.fillRect(
    0,
    H - Math.max(4, H / 128),
    W * (time / effectiveDuration),
    Math.max(4, H / 128),
  );
  if ($("scrub")) {$("scrub").max=effectiveDuration;$("scrub").value=time;}
  if ($("stamp"))
    $("stamp").textContent = `${time.toFixed(1)} / ${effectiveDuration.toFixed(1)}s`;
  if (project.music && playing && !audition) {
    if (!musicPlayer || musicPlayer.dataset.key !== project.music) {
      musicPlayer?.pause();
      musicPlayer = new Audio(mediaURL(project.music));
      musicPlayer.dataset.key = project.music;
      musicPlayer.loop = true;
    }
    if (
      musicPlayer.duration &&
      Math.abs(musicPlayer.currentTime - (time % musicPlayer.duration)) > 0.4
    )
      musicPlayer.currentTime = time % musicPlayer.duration;
    musicPlayer.volume = project.mode === "soft" ? 0.1 : 0.65;
    musicPlayer.play().catch(() => {});
  } else musicPlayer?.pause();
}
function animate(now) {
  if (playing && project) {
    time += (now - lastTick) / 1000;
    const limit=project.mode==="interview"&&compiledSignature===JSON.stringify(project)?compiledTimeline.duration:project.duration;
    if(time>=limit)time=0;
    lastTick = now;
  }
  if (["editor", "export", "template-preview"].includes(screen) && project)
    syncPreview();
  requestAnimationFrame(animate);
}
function exportScreen() {
  app.append(
    heading(
      "Your story, ready to go.",
      "Take one last look, choose your size, then export a full-quality MP4.",
    ),
  );
  const layout = el("div", undefined, "export-layout");
  layout.append(stage());
  const fields = el("div", undefined, "export-fields");
  append(
    fields,
    el("h2", "Export settings"),
    el(
      "p",
      `MP4 · ${ratioInfo().width} × ${ratioInfo().height} · ${ratioInfo().id} · ${project.duration} seconds`,
    ),
  );
  ratioPicker(fields);
  makeInput(fields, "File name", project.name, (v) =>
    change(() => (project.name = v)),
  );
  const consent = {};
  function check(key, text) {
    const label = el("label", undefined, "check"),
      input = el("input");
    input.type = "checkbox";
    input.required = true;
    input.setAttribute("aria-required", "true");
    label.append(input, el("span", text));
    label.lastChild.append(el("span", " *", "required-marker"));
    input.onchange = () => (consent[key] = input.checked);
    fields.append(label);
  }
  if(project.brand?.name||project.brand?.website)check("brand","These brand details are correct for this client.");
  check(
    "media",
    "I have permission to use this media and show everyone visible.",
  );
  if (project.music) check("music", "I have permission to use this music.");
  if (!catalog.fonts.some((f) => f.id === project.font) || (project.caption_font&&!catalog.fonts.some(f=>f.id===project.caption_font)))
    check("font", "I have permission to use my uploaded fonts.");
  append(
    fields,
    button(
      "Export MP4",
      async () => {
        try {
          const job = await api("/api/exports", { draft: project, consent });
          toast("Export started. You can keep editing.");
          await poll();
        } catch (e) {
          toast(e.message);
        }
      },
      "primary",
    ),
    button("Save as draft", () => save()),
    el(
      "div",
      "Check crops, text placement and the final audio before sharing. Speech captions can be generated and corrected in Transcription. Face tracking and final quality approval still need review.",
      "muted-note",
    ),
  );
  layout.append(fields);
  app.append(layout);
  app.append(el("h2", "Your exports", "section-head"));
  const jobs = el("div");
  jobs.id = "jobs";
  app.append(jobs);
  renderJobs();
}
function renderJobs() {
  const container = $("jobs");
  if (!container) return;
  const jobs = state.jobs
    .filter((j) => j.timeline?.project_id === project.id)
    .slice()
    .reverse();
  if (!jobs.length) {
    container.replaceChildren(el("p", "Your exports will appear here."));
    return;
  }
  const old = new Map([...container.children].map((n) => [n.dataset.id, n]));
  if (!container.querySelector(".job")) container.replaceChildren();
  for (const j of jobs) {
    const sig = JSON.stringify(j);
    if (old.get(j.id)?.dataset.sig === sig) continue;
    const box = el("div", undefined, "job");
    box.dataset.id = j.id;
    box.dataset.sig = sig;
    append(
      box,
      el("h3", `${j.name} · v${j.version}`),
      el(
        "p",
        j.status === "ready_for_review"
          ? "Ready to download"
          : j.status === "rendering"
            ? "Rendering your full-quality video…"
            : j.status === "queued"
              ? "Queued for export"
              : j.error || "Export failed",
      ),
    );
    if (j.result) {
      const v = el("video");
      v.src = mediaURL(j.result.video_key);
      v.controls = true;
      v.preload = "metadata";
      const a = el("a", "Download MP4", "download");
      a.href = v.src;
      a.download = (j.name || "video") + ".mp4";
      append(box, v, a);
      if(j.timeline?.social_caption){const copy=el('textarea');copy.readOnly=true;copy.value=j.timeline.social_caption;copy.setAttribute('aria-label','Social caption from included answers');append(box,el('h3','Social caption — review before posting'),copy,button('Download social caption',()=>downloadText('social-caption.txt',j.timeline.social_caption)));}
      if(j.timeline?.captions_srt)box.append(button('Download captions (.srt)',()=>downloadText('captions.srt',j.timeline.captions_srt)));
      if(j.timeline?.interview)box.append(el('p','Review the transcript and timings before publishing. Automatic re-transcription of the finished render remains unverified.'));
    }
    if (old.has(j.id)) old.get(j.id).replaceWith(box);
    else container.append(box);
  }
}
function render() {
  app.classList.toggle("studio-home", screen === "home");
  const navigation = {"library-nav": "content-library", "brand-profiles": "brand-profile", "campaign-nav": "campaigns", "queue-nav": "content-queue", "content-settings": "settings"};
  for (const [id, destination] of Object.entries(navigation)) {
    const active = screen === destination;
    $(id).classList.toggle("nav-active", active);
    if (active) $(id).setAttribute("aria-current", "page");
    else $(id).removeAttribute("aria-current");
  }
  $("save").hidden = !["upload", "mode", "templates", "editor", "export", "template-preview"].includes(screen);
  renderToken++;
  app.replaceChildren(pageNavigation());
  if (screen === "brand-profile") {
    brandProfileScreen();
    return;
  }
  if (screen === "template-preview") {
    templatePreviewScreen();
    return;
  }
  if (screen === "home") {
    if (state.settings) contentHome();
    else advancedHome();
    return;
  }
  if (screen === "advanced-home") return advancedHome();
  if (screen === "campaigns") return renderCampaigns();
  if (screen.startsWith("content-") || screen === "settings") return renderContentScreen();
  app.append(steps());
  if (screen === "upload") uploadScreen();
  else if (screen === "mode") modeScreen();
  else if (screen === "templates") templateScreen();
  else if (screen === "editor") editor();
  else if (screen === "export") exportScreen();
}
function renderUploadReport() {
  let box = $("upload-report");
  if (!uploadReport) return;
  if (!box) {
    box = el("section", undefined, "upload-report");
    box.id = "upload-report";
    app.prepend(box);
  }
  box.replaceChildren();
  box.setAttribute("role", "status");
  box.setAttribute("aria-live", "polite");
  const report = uploadReport;
  box.append(
    el(
      "strong",
      uploadBusy
        ? `Preparing ${report.finished + 1} of ${report.total}: ${report.current}`
        : `Upload finished: ${report.success} ready, ${report.errors.length} failed`,
    ),
  );
  const progress = el("progress");
  progress.max = report.total;
  progress.value = report.finished;
  progress.setAttribute("aria-label", "Files processed");
  box.append(progress);
  if (uploadBusy)
    box.append(
      el(
        "p",
        "HDR clips are converted automatically. This may take longer than a photo upload.",
      ),
    );
  for (const failure of report.errors)
    box.append(el("p", failure.name + ": " + failure.error, "upload-error"));
}
async function uploadAsset(file, role) {
  const query = new URLSearchParams({ name: file.name, role });
  const response = await fetch("/api/assets?" + query, {
    method: "POST", headers: { "X-Editor-Request": "1" }, body: file,
  });
  const asset = await response.json();
  if (!response.ok) throw Error(asset.error || "Could not process this file.");
  if (!state.assets.some(item => item.key === asset.key)) state.assets.push(asset);
  return asset;
}
async function upload(files, role) {
  const inputFiles = [...files];
  if (!inputFiles.length) return;
  if (uploadBusy) return toast("Wait for the current upload batch to finish.");
  const target = project;
  uploadBusy = true;
  uploadReport = {
    total: inputFiles.length,
    finished: 0,
    success: 0,
    errors: [],
    current: "",
  };
  app.classList.add("loading");
  for (const file of inputFiles) {
    uploadReport.current = file.name;
    renderUploadReport();
    try {
      if (role === "media" && target.media.length >= 40)
        throw Error(
          "This project already has 40 items. Start another video to add more.",
        );
      const a = await uploadAsset(file, role);
      if (role === "media")
        target.media.push({
          id: crypto.randomUUID(),
          key: a.key,
          in: 0,
          out: a.duration || undefined,
          caption: "",
        });
      else if (role === "music") target.music = a.key;
      else if (role === "logo") target.logo = a.key;
      else target.font = a.key;
      uploadReport.success++;
      await api("/api/projects", target);
      state.projects[target.id] = structuredClone(target);
    } catch (error) {
      uploadReport.errors.push({ name: file.name, error: error.message });
    }
    uploadReport.finished++;
    renderUploadReport();
  }
  uploadBusy = false;
  app.classList.remove("loading");
  render();
  renderUploadReport();
  toast(
    `${uploadReport.success} files ready${uploadReport.errors.length ? "; see failed files above." : "."}`,
  );
}
async function poll() {
  const current = await api("/api/state");
  if (contentBusy) return;
  state = current;
  if (state.settings) {
    refreshRecentContent();
    refreshVideoLibrary();
    refreshContentResult();
    refreshQueue();
    if (state.campaign_version) refreshCampaigns();
  }
  document.querySelectorAll(".transcription-progress").forEach(box=>box.refreshTranscription?.());
  renderJobs();
}
for (const [id, role] of [
  ["media-upload", "media"],
  ["music-upload", "music"],
  ["logo-upload", "logo"],
  ["font-upload", "font"],
])
  $(id).onchange = (e) => {
    upload(e.target.files, role);
    e.target.value = "";
  };
$("home").onclick = (e) => {
  e.preventDefault();
  if (uploadBusy) return toast("Wait for this upload batch to finish.");
  if (audition) endTemplatePreview();
  if (profileOnboarding) rememberProfileOnboarding();
  if (state?.settings) returnToCreation = false;
  save(false);
  go("home");
};
$("save").onclick = () => save();
$("library-nav").onclick = () => go("content-library");
$("campaign-nav").onclick = () => go("campaigns");
$("queue-nav").onclick = () => { if (state?.settings) go("content-queue"); };
$("content-settings").onclick = () => go("settings");
$("brand-profiles").onclick = () => {
  if (!state || screen === "brand-profile") return;
  if (audition) endTemplatePreview();
  save(false);
  profileWorkspaceId ||= Object.keys(state.brand_kits || {})[0] || null;
  go("brand-profile");
};
let profileWorkspaceId = null;
let profileOnboarding = false;

function loadScreenScript(src) {
  return new Promise((resolve, reject) => {
    const script = el("script");
    script.src = window.brandStudioHost ? new URL(src.replace(/^\//, ""), document.baseURI).href : src;
    script.onload = resolve;
    script.onerror = () => reject(Error("Could not load " + src));
    document.head.append(script);
  });
}

(async () => {
  try {
    const [publicCatalog, current] = await Promise.all([
      api("/api/catalog"),
      api("/api/state"),
    ]);
    // A local process started before the update still serves the old catalog shape.
    starterTemplates = publicCatalog.modes ? [] : publicCatalog.templates;
    catalog = publicCatalog.modes ? publicCatalog : await api("/api/catalog/advanced");
    state = current;
    state.projects ||= {};
    if (!publicCatalog.modes) {
      await Promise.all([
        loadScreenScript("/brand-profile.js"),
        ...(state.settings ? [loadScreenScript("/content.js")] : []),
        ...(state.campaign_version ? [loadScreenScript("/campaigns.js")] : []),
        ...(state.custom_version ? [loadScreenScript("/custom.js")] : []),
      ]);
      $("brand-profiles").hidden = false;
      $("content-settings").hidden = !state.settings;
      $("library-nav").hidden = !state.settings;
      $("queue-nav").hidden = !state.queue_version;
      $("campaign-nav").hidden = !state.campaign_version;
    }
    render();
    requestAnimationFrame(animate);
    setInterval(() => poll().catch(() => {}), 2500);
  } catch (e) {
    app.append(el("p", e.message));
  }
})();
