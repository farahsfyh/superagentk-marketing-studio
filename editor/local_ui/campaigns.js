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
  parent.append(labeledControl(label, input, "campaign-field"));
  return input;
}

function renderCampaigns() {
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
    for (const template of starterTemplates) {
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
  panel.append(form(false), form(true));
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
      for (const field of recipe?.inputs || []) {
        if (row.inputs[field.id]) line.append(el("p", field.label + " " + row.inputs[field.id]));
      }
      const photos = el("div", undefined, "campaign-photos");
      for (const key of row.asset_keys) {
        const photo = el("img");
        photo.src = mediaURL(key);
        photo.alt = state.assets.find(asset => asset.key === key)?.name || "Library photo";
        photo.loading = "lazy";
        photos.append(photo);
      }
      line.append(photos);
      if (pending) acceptance.push([row.id, contentCheck(line, "Accept this item", true, () => {})]);
      if (state.content_items?.[row.id]) line.append(button("View in content", () => showContent(row.id)));
      card.append(line);
    }
    if (pending) {
      const approved = contentCheck(card, "I reviewed the selected dates, inputs, and photos.", false, () => {});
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
