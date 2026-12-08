let campaignWorkspace = "";
let campaignPreview = null;
let campaignViewSignature = "";

function campaignTime(value) {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: "Asia/Kuala_Lumpur", dateStyle: "medium", timeStyle: "short",
  }).format(new Date(value));
}

function campaignField(parent, label, type, value = "") {
  const input = el(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") input.type = type;
  input.value = value;
  input.setAttribute("aria-label",label);
  parent.append(labeledControl(label, input, "campaign-field"));
  return input;
}

async function renderCampaigns() {
  const campaignTemplates=starterTemplates;
  if(screen!=="campaigns")return;
  const panel = el("section", undefined, "campaign-page");
  append(app, panel);
  append(panel, heading("Campaigns", "Plan dated posts, review them, and generate the videos in the background."));
  const kits = state.brand_kits;
  const workspace = el("select");
  for (const [key, kit] of Object.entries(kits)) {
    const option = el("option", kit.profile?.business_name || kit.name || key);
    option.value = key;
    workspace.append(option);
  }
  if (!workspace.options.length) {
    panel.append(button("Create a Brand Profile", () => $("brand-profiles").click(), "primary"));
    return;
  }
  workspace.value = kits[campaignWorkspace] ? campaignWorkspace : workspace.options[0].value;
  campaignWorkspace = workspace.value;
  workspace.onchange = () => {
    campaignWorkspace = workspace.value;
    campaignPreview = null;
    render();
  };
  panel.append(labeledControl("Brand Profile", workspace, "campaign-field campaign-brand-field"));

  const rule = state.campaign_rules[campaignWorkspace] || {};
  const platforms = state.publishing_options[campaignWorkspace]?.platforms || [];
  let requestId = null;
  const form = (weekly) => {
    const body = el("section", undefined, "content-panel campaign-form");
    body.append(el("h2", weekly ? "Weekly autopilot" : "New campaign"));
    if (weekly) body.append(el("p", rule.enabled ? "On · Plans next week every Monday in Kuala Lumpur."
      : "Off · Enable a rule to plan next week’s posts every Monday in Kuala Lumpur."));
    const brief = weekly ? null : campaignField(body, "Campaign brief", "textarea");
    if (brief) {
      brief.required = true;
      brief.maxLength = 500;
      brief.rows = 4;
      brief.placeholder = "Raya promo, 20% off all courses, 1–14 March 2027, 3 posts a week";
    }
    const schedule = el("div", undefined, "campaign-schedule" + (weekly ? " campaign-schedule-weekly" : ""));
    const start = weekly ? null : campaignField(schedule, "Campaign start", "date");
    const end = weekly ? null : campaignField(schedule, "Campaign end", "date");
    const rate = campaignField(schedule, "Posts per week", "number", weekly ? rule.rate || 3 : "");
    body.append(schedule);
    rate.min = 1;
    rate.max = 7;
    rate.required = weekly;
    const platformBox = el("fieldset", undefined, "campaign-platforms");
    platformBox.append(el("legend", "Platforms"));
    const platformOptions = el("div", undefined, "campaign-platform-options");
    platformBox.append(platformOptions);
    const picks = platforms.map(platform => [platform, contentCheck(platformOptions, platform,
      weekly && rule.platforms ? rule.platforms.includes(platform) : true, () => {})]);
    body.append(platformBox);
    const recipes = el("fieldset", undefined, "campaign-templates");
    recipes.append(el("legend", "Templates and approved inputs"));
    const choices = [];
    for (const template of campaignTemplates) {
      if (weekly && template.inputs.some(field => field.type === "date")) continue;
      const details = el("details", undefined, "campaign-template");
      details.append(el("summary", template.name));
      if (template.guidance) details.append(el("p", template.guidance, "template-guidance"));
      if (template.photo_guidance) details.append(el("p", template.photo_guidance, "template-photo-guidance"));
      const selected = contentCheck(details, "Use this template", Boolean(weekly && rule.templates?.includes(template.id)), () => {});
      const fields = template.inputs.map(field => {
        const input = el("input");
        input.type = field.type;
        input.value = weekly ? rule.inputs?.[template.id]?.[field.id] || "" : "";
        return [field.id, appendTemplateField(details, template, field, input)];
      });
      const showRequirements = () => fields.forEach(([id, control]) => {
        control.required = selected.checked && template.inputs.find(field => field.id === id).required;
      });
      selected.addEventListener("change", showRequirements);
      showRequirements();
      recipes.append(details);
      choices.push([template.id, selected, fields, details]);
    }
    body.append(recipes);
    const permissions = el("div", undefined, "campaign-permissions");
    body.append(permissions);
    const permission = contentCheck(permissions, "I have permission to use the Brand Profile photos.",
      Boolean(weekly && rule.permission), () => {});
    const reviewed = weekly ? contentCheck(permissions, "I reviewed the weekly templates and inputs.", false, () => {}) : null;
    permission.required = true;
    if (reviewed) reviewed.required = true;
    const read = () => {
      const selected = choices.filter(([, input]) => input.checked);
      return {
        workspace_id: campaignWorkspace, platforms: picks.filter(([, input]) => input.checked).map(([key]) => key),
        templates: selected.map(([key]) => key), rate: rate.value ? Number(rate.value) : null, permission: permission.checked,
        inputs: Object.fromEntries(selected.map(([key, , fields]) => [key,
          Object.fromEntries(fields.map(([id, input]) => [id, input.value.trim()]))])),
      };
    };
    const actions = el("div", undefined, "actions campaign-actions");
    if (weekly) {
      append(actions, button("Dry-run next week", () => contentAction(async () => {
        campaignPreview = await api("/api/campaigns/dry-run", read());
        refreshCampaigns();
      })), button(rule.enabled ? "Save weekly rule" : "Enable weekly autopilot", () => contentAction(async () => {
        await api("/api/campaigns/rule", {...read(), enabled: true, reviewed: reviewed.checked});
        state = await api("/api/state");
        render();
      }), "primary"));
      if (rule.enabled) actions.append(button("Turn autopilot off", () => contentAction(async () => {
        await api("/api/campaigns/rule", {workspace_id: campaignWorkspace, enabled: false});
        state = await api("/api/state");
        render();
      })));
    } else {
      body.oninput = () => { if (!contentBusy) requestId = null; };
      const briefFields = () => ({...read(), brief: brief.value.trim(), start: start.value, end: end.value});
      actions.append(button("Suggest dates and inputs", () => contentAction(async () => {
        const draft = await api("/api/campaigns/suggest", briefFields());
        start.value = draft.start;
        end.value = draft.end;
        rate.value = draft.rate;
        for (const [key, check, fields, details] of choices) {
          check.checked = draft.templates.includes(key);
          check.dispatchEvent(new Event("change"));
          details.open = check.checked;
          for (const [id, field] of fields) field.value = draft.inputs[key]?.[id] || "";
        }
        requestId = null;
      })));
      actions.append(button("Plan campaign", () => contentAction(async () => {
        requestId ||= crypto.randomUUID();
        await api("/api/campaigns", {...briefFields(), id: requestId});
        state = await api("/api/state");
        refreshCampaigns();
      }), "primary"));
    }
    body.append(actions);
    return body;
  };
  if(state.source_template_version){
    panel.append(sourceCampaignForm(false,rule,platforms));
    if(rule.enabled && rule.engine!=='source-v1'){
      const legacy=el('section',undefined,'content-panel');append(legacy,el('h2','Existing weekly autopilot'),el('p','Your saved rule keeps its original templates. Turn it off before replacing it with a source-based rule.'),button('Turn off existing rule',()=>contentAction(async()=>{await api('/api/campaigns/rule',{workspace_id:campaignWorkspace,enabled:false});state=await api('/api/state');render();}),'quiet'));panel.append(legacy);
    }else panel.append(sourceCampaignForm(true,rule,platforms));
  }else panel.append(form(false),form(true));
  const plans = el("section");
  plans.id = "campaign-plans";
  panel.append(plans);
  campaignViewSignature = "";
  refreshCampaigns();
}

function refreshCampaigns() {
  const target = $("campaign-plans");
  if (!target) return;
  const campaigns = Object.values(state.campaigns || {}).filter(plan => plan.workspace_id === campaignWorkspace).reverse();
  const notifications = Object.values(state.campaign_notifications || {})
    .filter(notice => notice.workspace_id === campaignWorkspace).reverse().slice(0, 20);
  const signature = JSON.stringify([campaigns, campaignPreview, notifications]);
  if (signature === campaignViewSignature) return;
  campaignViewSignature = signature;
  target.replaceChildren();
  const list = el("section", undefined, "content-panel");
  list.append(el("h2", "Notifications"));
  if (!notifications.length) list.append(el("p", "No notifications yet."));
  for (const notice of notifications) list.append(el("p", notice.message + " · " + campaignTime(notice.time)));
  target.append(list);
  const plans = campaignPreview?.workspace_id === campaignWorkspace ? [campaignPreview, ...campaigns] : campaigns;
  for (const plan of plans) {
    const card = el("section", undefined, "content-panel");
    card.append(el("h2", plan.brief));
    if(plan.items.some(row=>!row.engine))card.append(el("p","Saved campaign · original templates preserved","muted"));
    const pending = plan.status === "planned" && !plan.dry_run;
    if (plan.dry_run) card.append(el("p", "Dry run · Preview only"));
    const acceptance = [];
    for (const row of plan.items) {
      const line = el("section", undefined, "campaign-row");
      line.append(el("h3", row.angle));
      const labels = {planned: "Planned", waiting: "Waiting for a generation slot", removed: "Removed",
        queued: "Queued", writing: "Writing", rendering: "Rendering", ready: "Video ready", failed: "Failed"};
      line.append(el("p", (labels[row.status] || row.status) + (row.error ? " · " + row.error : "")));
      for (const group of row.deliveries) {
        line.append(el("p", campaignTime(group.schedule_at) + " MYT · " + group.platforms.join(", ")));
      }
      const recipe = starterTemplates.find(template => template.id === row.template);
      if(row.engine==='source-v1'){
        line.append(el('p',recipe?.name||row.template,'campaign-template-name'));
        if(row.source_text)line.append(el('p',row.source_text,'campaign-source-excerpt'));
        line.append(el('small',[row.chips?.size,row.chips?.style,row.chips?.length].filter(Boolean).join(' · ')));
      }
      for (const field of recipe?.inputs || []) {
        if (row.inputs[field.id]) line.append(el("p", field.label + " " + row.inputs[field.id]));
      }
      const photos = el("div", undefined, "campaign-photos");
      for (const key of row.asset_keys) {
        const asset=state.assets.find(asset=>asset.key===key);
        if(asset?.kind==='image'){const photo=el('img');photo.src=mediaURL(key);photo.alt=asset.name;photo.loading='lazy';photos.append(photo);}
        else photos.append(el('span',asset?.name||'Source file','campaign-file-chip'));
      }
      line.append(photos);
      if (pending) acceptance.push([row.id, contentCheck(line, "Accept this item", true, () => {})]);
      if (state.content_items?.[row.id]) line.append(button("View in content", () => showContent(row.id)));
      card.append(line);
    }
    if (pending) {
      const approved = contentCheck(card, "I reviewed the selected dates, sources and video settings.", false, () => {});
      card.append(button("Generate all accepted items", () => contentAction(async () => {
        await api("/api/campaigns/generate", {id: plan.id, reviewed: approved.checked,
          accepted: acceptance.filter(([, check]) => check.checked).map(([key]) => key)});
        state = await api("/api/state");
        refreshCampaigns();
      }), "primary"));
    }
    target.append(card);
  }
}

const sourceCampaignDrafts={};
function sourceCampaignForm(weekly,rule,platforms){
  const id=campaignWorkspace+(weekly?':weekly':':campaign');
  const draft=sourceCampaignDrafts[id] ||= {brief:'',start:'',end:'',rate:weekly?(rule.rate||3):3,templates:weekly&&rule.engine==='source-v1'?(rule.templates||[]):[],inputs:structuredClone(weekly&&rule.engine==='source-v1'?(rule.inputs||{}):{}),platforms:weekly?(rule.platforms||platforms):[...platforms],permission:Boolean(weekly&&rule.permission)};
  const body=el('section',undefined,'content-panel campaign-form source-campaign-form');
  append(body,el('h2',weekly?'Weekly autopilot':'New campaign'),el('p',weekly?'Reuse approved sources to plan next week. Fresh photos and recordings are required when previously used files are excluded.':'Set your dates, pick templates and add the sources each video will use. Review the plan before generating.','muted'));
  const bind=(parent,label,type,key)=>{const field=campaignField(parent,label,type,draft[key]);field.oninput=()=>draft[key]=field.value;return field;};
  let brief;
  if(!weekly){brief=bind(body,'Campaign brief','textarea','brief');brief.required=true;brief.maxLength=500;brief.rows=3;brief.placeholder='What is this campaign about, who is it for, and what should viewers do?';}
  const schedule=el('div',undefined,'campaign-schedule'+(weekly?' campaign-schedule-weekly':''));
  if(!weekly){bind(schedule,'First posting date','date','start').required=true;bind(schedule,'Last posting date','date','end').required=true;}
  const rate=bind(schedule,'Posts per week','number','rate');rate.min=1;rate.max=7;rate.required=true;body.append(schedule);
  const channels=el('fieldset',undefined,'campaign-platforms');channels.append(el('legend','Publishing platforms'));
  const channelOptions=el('div',undefined,'campaign-platform-options');channels.append(channelOptions);
  platforms.forEach(platform=>contentCheck(channelOptions,platform,draft.platforms.includes(platform),checked=>{draft.platforms=checked?[...new Set([...draft.platforms,platform])]:draft.platforms.filter(p=>p!==platform);}));body.append(channels);
  const recipes=el('section',undefined,'source-campaign-templates');recipes.append(el('h3','Templates and sources'));
  for(const template of starterTemplates){
    const brand=state.brand_kits[campaignWorkspace]?.profile||{};
    const defaults={...template.defaults,lang:brand.languages?.[0]||template.defaults.lang,tone:({playful:'funny',professional:'bold',friendly:'heartwarming',premium:'dramatic',bold:'bold'})[brand.tone]||template.defaults.tone};
    const website=brand.contact?.website||'';
    const data=draft.inputs[template.id] ||= {source_text:template.id==='story-from-website'&&website?(/^https?:\/\//i.test(website)?website:'https://'+website):'',asset_keys:[],chips:defaults};
    if(weekly&&data.chips.ending==='upcoming event')data.chips.ending='CTA';
    const card=el('details',undefined,'campaign-template source-campaign-template');card.open=draft.templates.includes(template.id);
    card.append(el('summary',template.name));
    contentCheck(card,'Include this template',draft.templates.includes(template.id),checked=>{draft.templates=checked?[...new Set([...draft.templates,template.id])]:draft.templates.filter(t=>t!==template.id);});
    card.append(el('p',template.description,'muted'));
    const input=el('textarea');input.rows=3;input.value=data.source_text;input.placeholder=template.required_prompt;input.oninput=()=>data.source_text=input.value;
    card.append(labeledControl('Source link or text',input));
    const upload=el('input');upload.type='file';upload.multiple=true;upload.accept='.pdf,.docx,.xlsx,.csv,.txt,.png,.jpg,.jpeg,.webp,.mp4,.mov,.webm,.mp3,.wav,.m4a,.ogg';upload.setAttribute('aria-label','Upload sources for '+template.name);
    const files=el('div',undefined,'campaign-source-files');
    const drawFiles=()=>{files.replaceChildren();data.asset_keys.forEach((key,index)=>{const asset=state.assets.find(a=>a.key===key);const row=el('div',undefined,'campaign-source-file');append(row,el('span',asset?.name||'Source file'),button('↑',()=>{if(index){[data.asset_keys[index-1],data.asset_keys[index]]=[key,data.asset_keys[index-1]];drawFiles();}},'quiet'),button('↓',()=>{if(index<data.asset_keys.length-1){[data.asset_keys[index],data.asset_keys[index+1]]=[data.asset_keys[index+1],key];drawFiles();}},'quiet'),button('Remove',()=>{data.asset_keys=data.asset_keys.filter(k=>k!==key);drawFiles();},'quiet'));files.append(row);});};drawFiles();
    upload.onchange=()=>contentAction(async()=>{const failures=[];for(const file of [...upload.files]){try{data.asset_keys.push((await uploadAsset(file,'source')).key);}catch(error){failures.push(file.name+' — '+error.message);}}drawFiles();if(failures.length)notice.textContent=failures.join(' · ');});
    append(card,upload,files);
    const library=state.brand_kits[campaignWorkspace]?.profile?.photo_library||[];
    if(library.length){const available=el('details',undefined,'source-library');available.append(el('summary','Use brand photos'));library.forEach(photo=>{const asset=state.assets.find(a=>a.key===photo.asset_key);if(!asset)return;contentCheck(available,asset.name,data.asset_keys.includes(asset.key),checked=>{data.asset_keys=checked?[...new Set([...data.asset_keys,asset.key])]:data.asset_keys.filter(k=>k!==asset.key);drawFiles();});});card.append(available);}
    const settings=el('details',undefined,'campaign-video-settings');settings.append(el('summary','Video settings'));
    const grid=el('div',undefined,'source-chips');
    Object.entries(template.chips).forEach(([key,values])=>{let allowed=weekly&&key==='ending'?values.filter(v=>v!=='upcoming event'):values;const select=el('select');allowed.forEach((value,i)=>{const option=el('option',key==='lang'?languageName(value):typeof value==='boolean'?(value?'On':'Off'):String(value));option.value=String(i);select.append(option);});select.value=String(allowed.indexOf(data.chips[key]));select.onchange=()=>data.chips[key]=allowed[Number(select.value)];grid.append(labeledControl(sourceChipLabels[key]||key,select));});append(settings,grid);card.append(settings);recipes.append(card);
  }
  body.append(recipes);
  contentCheck(body,'I have permission to use these sources, music and visible people.',draft.permission,value=>draft.permission=value).required=true;
  const notice=el('p',undefined,'source-inline');notice.setAttribute('role','status');body.append(notice);
  const read=()=>({engine:'source-v1',workspace_id:campaignWorkspace,brief:weekly?'Weekly source campaign':draft.brief,start:draft.start,end:draft.end,rate:Number(draft.rate),templates:draft.templates,inputs:draft.inputs,platforms:draft.platforms,permission:draft.permission});
  const act=fn=>contentAction(async()=>{notice.textContent='';try{await fn();}catch(error){notice.textContent=error.message;}});
  const actions=el('div',undefined,'campaign-actions');
  if(weekly){
    let reviewed=false;contentCheck(body,'I reviewed the sources and settings for this weekly rule.',false,value=>reviewed=value).required=true;
    actions.append(button('Preview next week',()=>act(async()=>{campaignPreview=await api('/api/campaigns/dry-run',read());refreshCampaigns();}),'quiet'));
    actions.append(button(rule.enabled?'Save weekly rule':'Enable weekly autopilot',()=>act(async()=>{await api('/api/campaigns/rule',{...read(),enabled:true,reviewed});state=await api('/api/state');render();}),'primary'));
    if(rule.enabled)actions.append(button('Turn off',()=>act(async()=>{await api('/api/campaigns/rule',{workspace_id:campaignWorkspace,enabled:false});state=await api('/api/state');render();}),'quiet'));
  }else actions.append(button('Preview campaign plan',()=>act(async()=>{await api('/api/campaigns',{...read(),id:crypto.randomUUID()});state=await api('/api/state');refreshCampaigns();}),'primary'));
  body.append(actions);return body;
}
