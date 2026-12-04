let creation = null;
let returnToCreation = false;
let resultId = null;
let contentBusy = false;
const contentStages = {
  queued: "Waiting to start", writing: "Writing the story…", rendering: "Rendering…",
};
const contentStatuses = {
  approved: "Approved", scheduled: "Scheduled", submitted: "Submitted", posted: "Posted", failed: "Failed",
};

function contentStatus(item) {
  return contentStatuses[item.status] || contentStages[item.progress] || "Ready for review";
}

function pickContentTemplate(template) {
  const kits = state.brand_kits || {};
  creation = {
    template, workspace: kits[profileWorkspaceId] ? profileWorkspaceId : Object.keys(kits)[0],
    inputs: {}, keys: [], automatic: false, formats: [["event-recap", "promo-offer", "showcase-tour", "testimonial-quote", "tips-explainer"].includes(template.id) ? "16:9" : "9:16"], permission: false,
  };
  go("content-details");
}

const templateCoverCopy = {
  "before-after": ["A little change.", "A big story.", "BEFORE / AFTER"],
  "countdown": ["Something good", "is on its way.", "THE COUNTDOWN"],
  "event-recap": ["Good moments.", "Great stories.", "THE RECAP"],
  "promo-offer": ["Your next", "big thing.", "MAKE AN ANNOUNCEMENT"],
  "showcase-tour": ["Every detail", "has a story.", "TAKE A CLOSER LOOK"],
  "testimonial-quote": ["Real words.", "Real impact.", "YOUR CUSTOMER’S WORDS"],
  "tips-explainer": ["A little", "know-how.", "THREE THINGS TO KNOW"],
};

function templateCover(template) {
  const lines = templateCoverCopy[template.id] || [template.name, "", "YOUR NEXT STORY"];
  const cover = el("div", undefined, "template-cover cover-" + template.id);
  cover.setAttribute("aria-label", template.name + " layout illustration, not a rendered video");
  cover.setAttribute("role", "img");
  append(cover, el("span", lines[2], "cover-kicker"));
  const art = el("div", undefined, "cover-art");
  art.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 3; i++) art.append(el("span"));
  const title = el("div", undefined, "cover-title");
  append(title, el("span", lines[0]), el("span", lines[1]));
  append(cover, art, title, el("span", "Layout preview", "cover-caption"));
  return cover;
}

function contentGallery() {
  const grid = el("div", undefined, "template-grid content-template-grid");
  for (const template of starterTemplates) {
    const card = el("article", undefined, "card content-template-card");
    if (template.preview) {
      const video = el("video", undefined, "content-sample");
      video.src = template.preview.video;
      video.poster = template.preview.poster;
      video.muted = video.loop = video.playsInline = true;
      video.preload = "none";
      video.tabIndex = 0;
      video.setAttribute("aria-label", template.name + " muted sample");
      card.onpointerenter = video.onfocus = () => video.play().catch(() => {});
      card.onpointerleave = video.onblur = () => video.pause();
      const preview = el("div", undefined, "template-media");
      append(preview, video, el("span", "Video preview", "cover-caption"));
      card.append(preview);
    } else card.append(templateCover(template));
    const body = el("div", undefined, "card-body");
    const heading = el("div", undefined, "template-card-heading");
    append(heading, el("h3", template.name), el("span", template.id === "testimonial-quote" ? "Length fits quotes" : template.id === "showcase-tour" ? "12–48s" : Number(template.duration.toFixed(1)) + "s", "template-duration"));
    append(body, heading, el("p", template.description));
    const choose = button("Use template", () => pickContentTemplate(template), "template-use");
    choose.setAttribute("aria-label", "Use " + template.name);
    const arrow = el("span", "↗");
    arrow.setAttribute("aria-hidden", "true");
    choose.append(arrow);
    body.append(choose);
    grid.append(append(card, body));
  }
  return grid;
}

function showContent(id) {
  resultId = id;
  go("content-result");
}

function refreshRecentContent() {
  const recent = $("recent-content");
  if (!recent) return;
  const items = Object.values(state.content_items || {}).reverse();
  const signature = JSON.stringify(items.map(item => [item.id, contentStatus(item), item.creative_plan?.title]));
  if (recent.dataset.signature === signature) return;
  recent.dataset.signature = signature;
  recent.replaceChildren();
  if (!items.length) {
    const empty = el("div", undefined, "content-empty");
    const art = el("div", undefined, "empty-story");
    art.setAttribute("aria-hidden", "true");
    const copy = el("div");
    append(copy, el("h3", "A home for your next story"),
      el("p", "Your videos and captions will appear here, ready to review."));
    append(empty, art, copy, button("Create your first video", () => go("content-templates"), "quiet"));
    recent.append(empty);
  }
  for (const item of items) {
    const template = starterTemplates.find(template => template.id === item.template);
    const row = el("article", undefined, "card recent");
    append(row, el("h3", item.creative_plan?.title || template?.name || "Video"),
      el("span", contentStatus(item), "pill"),
      button("View", () => showContent(item.id), "small"));
    recent.append(row);
  }
}

function contentHome() {
  const hero = el("section", undefined, "studio-hero");
  const copy = el("div", undefined, "studio-hero-copy");
  const title = el("h1");
  append(title, el("span", "Your next great post"), el("em", "starts here."));
  append(copy, el("span", "YOUR CONTENT, ON AUTOPILOT", "hero-eyebrow"), title,
    el("p", "Bring your photos. Pick a look. Make a video that feels like your brand."));
  const actions = el("div", undefined, "studio-hero-actions");
  const create = button("Create content", () => go("content-templates"), "primary hero-create");
  const arrow = el("span", "↗");
  arrow.setAttribute("aria-hidden", "true");
  create.append(arrow);
  actions.append(create);
  if (state.campaign_version) actions.append(button("Plan a campaign", () => go("campaigns"), "hero-campaign"));
  copy.append(actions);
  const steps = el("ol", undefined, "hero-steps");
  for (const [index, [name, detail]] of [
    ["Pick your look", "A template for every kind of story."],
    ["Make it your brand", "Your photos, colours and voice."],
    ["Review. Then share.", "Captions and a video, together."],
  ].entries()) {
    const item = el("li");
    const words = el("div");
    append(words, el("strong", name), el("span", detail));
    append(item, el("span", String(index + 1).padStart(2, "0"), "hero-step-number"), words);
    steps.append(item);
  }
  append(hero, copy, steps);
  app.append(hero);
  if (state.settings?.advanced_editor) {
    const advanced = el("a", "Advanced edit", "content-advanced");
    advanced.href = "#advanced-edit";
    advanced.onclick = (event) => { event.preventDefault(); go("advanced-home"); };
    app.append(advanced);
  }
  const templateHeading = el("div", undefined, "studio-section-heading");
  append(templateHeading, el("h2", "A little inspiration. A lot of possibility."),
    el("span", starterTemplates.length + " templates · Your real photos"));
  append(app, templateHeading, contentGallery(), el("h2", "Your content", "section-head"));
  const recent = el("div", undefined, "recent-grid");
  recent.id = "recent-content";
  app.append(recent);
  refreshRecentContent();
}

function labeledControl(label, control, className) {
  return append(el("label", undefined, className), el("span", label), control);
}

function contentCheck(parent, label, value, update) {
  const input = el("input");
  input.type = "checkbox";
  input.checked = value;
  input.onchange = () => update(input.checked);
  parent.append(labeledControl(label, input, "content-check"));
  return input;
}

async function contentAction(action) {
  if (contentBusy) return;
  contentBusy = true;
  const origin = app.firstElementChild;
  origin?.setAttribute("aria-busy", "true");
  const buttons = [...app.querySelectorAll("button:not(:disabled)")];
  buttons.forEach(button => { button.disabled = true; });
  try {
    await action();
  } catch (error) {
    toast(error.message);
  } finally {
    contentBusy = false;
    origin?.removeAttribute("aria-busy");
    buttons.forEach(button => { button.disabled = false; });
    if (resultId && screen === "content-result") refreshContentResult();
    refreshQueue();
    if (state.campaign_version) refreshCampaigns();
  }
}

let templateFieldSequence = 0;

function appendTemplateField(parent, recipe, field, input) {
  const group = el("div", undefined, "template-input-field");
  group.append(labeledControl(field.label, input));
  const descriptions = [];
  for (const [kind, value] of [["help", field.help], ["example", field.example]]) {
    if (!value) continue;
    const note = el("small", (kind === "example" ? "Example only: " : "") + value, "template-input-" + kind);
    note.id = "template-input-note-" + (++templateFieldSequence);
    descriptions.push(note.id);
    group.append(note);
  }
  if (descriptions.length) input.setAttribute("aria-describedby", descriptions.join(" "));
  input.maxLength = (recipe.id === "before-after" && field.id === "change") || (recipe.id === "countdown" && field.id === "event") ? 72 : 500;
  if (recipe.id === "event-recap" && field.id === "event") input.maxLength = 96;
  if (recipe.id === "promo-offer" && field.id === "offer") input.maxLength = 180;
  if (recipe.id === "promo-offer" && field.id === "cta") input.maxLength = 144;
  if (recipe.id === "testimonial-quote") input.maxLength = field.id.startsWith("by_") ? 60 : 300;
  if (recipe.id === "tips-explainer") input.maxLength = field.id === "topic" ? 72 : 60;
  parent.append(group);
  return input;
}

function contentDetails() {
  const draft = creation;
  const recipe = draft.template;
  const mixedMedia = recipe.media.includes("video");
  const kits = state.brand_kits || {};
  append(app, heading(mixedMedia ? "2. Add details and media" : "2. Add details and photos", recipe.name),
    button("Back to templates", () => go("content-templates"), "quiet"));
  if (!Object.keys(kits).length) {
    append(app, el("p", "Add a brand profile to reuse your business details and photo library."),
      button("Set up brand profile", () => {
        returnToCreation = true;
        go("brand-profile");
      }, "primary"));
    return;
  }
  const form = el("form", undefined, "content-form");
  if (recipe.guidance) form.append(el("p", recipe.guidance, "template-guidance"));
  form.append(el("p", "Use short, factual phrases. Examples are for guidance only and are not filled in for you. The selected Brand profile sets the video language.", "template-form-note"));
  const brand = el("select");
  brand.required = true;
  for (const kit of Object.values(kits)) {
    const option = el("option", kit.profile.business_name || kit.name);
    option.value = kit.id;
    brand.append(option);
  }
  brand.value = draft.workspace || brand.options[0].value;
  draft.workspace = brand.value;
  brand.onchange = () => {
    draft.workspace = brand.value;
    draft.keys = [];
    draft.automatic = false;
    draft.permission = false;
    render();
  };
  form.append(labeledControl("Brand profile", brand));
  for (const field of recipe.inputs) {
    const input = el("input");
    input.type = field.type;
    input.required = field.required;
    input.maxLength = 500;
    input.value = draft.inputs[field.id] || "";
    input.oninput = () => { draft.inputs[field.id] = input.value; };
    appendTemplateField(form, recipe, field, input);
  }

  const { min, max } = recipe.photos;
  const library = kits[draft.workspace].profile.photo_library || [];
  const photos = el("fieldset", undefined, "content-photos");
  const mediaWord = mixedMedia ? "photos or video clips" : "photos";
  append(photos, el("legend", mixedMedia ? "Photos and video clips" : "Photos"), el("p", min === max ? "Choose " + min + " " + mediaWord + "."
    : "Choose " + min + " to " + max + " " + mediaWord + "."));
  if (recipe.photo_guidance) photos.append(el("p", recipe.photo_guidance, "template-photo-guidance"));
  const upload = el("input");
  upload.type = "file";
  upload.accept = mixedMedia ? ".jpg,.jpeg,.png,.webp,.mp4,.mov" : ".jpg,.jpeg,.png,.webp";
  upload.multiple = true;
  upload.disabled = draft.automatic;
  upload.setAttribute("aria-label", mixedMedia ? "Upload photos or video clips" : "Upload photos");
  upload.onchange = () => {
    const files = [...upload.files];
    upload.disabled = true;
    return contentAction(async () => {
      const failures = [];
      const batch = files.slice(0, Math.max(0, max - draft.keys.length));
      for (const file of batch) {
        try { draft.keys.push((await uploadAsset(file, mixedMedia ? "media" : "photo")).key); }
        catch (error) { failures.push(file.name + " — " + error.message); }
      }
      if (screen === "content-details" && creation === draft) render();
      if (failures.length) toast(failures.join("\n"));
      else if (batch.length < files.length) toast("Photo limit reached. Some files were skipped.");
    });
  };
  photos.append(upload);
  const auto = contentCheck(photos, "Let AI choose from the brand photo library", draft.automatic, value => {
    draft.automatic = value;
    render();
  });
  auto.disabled = library.length < min;
  if (!draft.automatic) {
    const selected = el("ol", undefined, "content-order");
    for (const key of draft.keys) {
      const row = el("li");
      const photo = asset(key);
      const remove = button("Remove", () => {
        draft.keys = draft.keys.filter(value => value !== key);
        render();
      }, "small");
      remove.type = "button";
      append(row, el("span", photo?.name || "Photo"), remove);
      selected.append(row);
    }
    if (draft.keys.length) photos.append(selected);
    const libraryGrid = el("div", undefined, "content-library");
    for (const entry of library) {
      const photo = asset(entry.asset_key);
      if (!photo || photo.unavailable) continue;
      const label = el("label");
      const image = el("img");
      image.src = mediaURL(photo.thumbnail || photo.key);
      image.alt = "";
      image.loading = "lazy";
      const check = el("input");
      check.type = "checkbox";
      check.checked = draft.keys.includes(photo.key);
      check.onchange = () => {
        if (check.checked && draft.keys.length >= max) {
          check.checked = false;
          return toast("Photo limit reached.");
        }
        draft.keys = check.checked ? [...draft.keys, photo.key] : draft.keys.filter(key => key !== photo.key);
        render();
      };
      libraryGrid.append(append(label, image, check, el("span", photo.name)));
    }
    if (libraryGrid.children.length) photos.append(libraryGrid);
  }
  if (recipe.id === "before-after")
    photos.append(el("p", "Select the before photo first, then the after photo."));
  contentCheck(photos, recipe.id === "testimonial-quote" ? "I have permission to publish these quotes and photos. Each portrait shows its quote’s author; other photos show products, places or general context. Quotes and photos are paired in order, repeating photos if needed." : "I have permission to use these photos and show the people in them.", draft.permission,
    value => { draft.permission = value; }).required = true;
  form.append(photos);
  const next = el("button", "Continue to formats", "primary");
  form.append(next);
  form.onsubmit = event => {
    event.preventDefault();
    if (contentBusy) return;
    if (!draft.automatic && draft.keys.length < min) return toast("Choose at least " + min + " photos.");
    go("content-formats");
  };
  app.append(form);
}

function contentFormats() {
  const draft = creation;
  append(app, heading("3. Choose formats", draft.template.name), button("Back to photos", () => go("content-details"), "quiet"));
  const form = el("form", undefined, "content-form");
  if (["event-recap", "promo-offer", "showcase-tour", "testimonial-quote", "tips-explainer"].includes(draft.template.id)) form.append(el("p", "Designed for landscape (16:9). Other ratios fit the complete widescreen composition, keeping all text and people visible.", "template-guidance"));
  for (const [ratio, label] of [["9:16", "Vertical (9:16)"], ["4:5", "Portrait (4:5)"], ["1:1", "Square (1:1)"], ["16:9", "Landscape (16:9)"]]) {
    if (!draft.template.formats.includes(ratio)) continue;
    contentCheck(form, label, draft.formats.includes(ratio), checked => {
      draft.formats = checked ? [...draft.formats, ratio] : draft.formats.filter(value => value !== ratio);
    });
  }
  form.append(el("button", "Generate", "primary"));
  form.onsubmit = event => {
    event.preventDefault();
    if (!draft.formats.length) return toast("Choose at least one format.");
    contentAction(async () => {
      const item = await api("/api/content", {
        workspace_id: draft.workspace, template: draft.template.id, inputs: draft.inputs,
        asset_keys: draft.keys, auto_select: draft.automatic, formats: draft.formats,
        permission: draft.permission,
      });
      state.content_items[item.id] = item;
      showContent(item.id);
    });
  };
  app.append(form);
}

async function reviseContent(item, change) {
  const next = await api("/api/content", { id: item.id, ...(change ? { change } : {}) });
  state.content_items[next.id] = next;
  showContent(next.id);
}

function refreshContentResult() {
  const panel = $("content-result");
  const item = state.content_items?.[resultId];
  if (!panel || !item) return;
  const readyJobs = new Map(state.jobs.filter(job => job.content_id === item.id && job.result)
    .map(job => [job.id, job.result]));
  const signature = JSON.stringify([item.id, item.status, item.progress, item.error, readyJobs.size, item.captions, item.post_results, item.post_error]);
  if (panel.dataset.signature === signature) return;
  panel.dataset.signature = signature;
  panel.replaceChildren();
  const template = starterTemplates.find(template => template.id === item.template);
  append(panel, heading(item.creative_plan?.title || template?.name || "Your video", contentStatus(item)));
  if (contentStages[item.progress]) {
    const progress = el("progress");
    progress.setAttribute("aria-label", contentStatus(item));
    if (item.progress === "rendering") {
      progress.max = item.formats.length;
      progress.value = readyJobs.size;
      panel.append(el("p", readyJobs.size + " of " + item.formats.length + " formats ready"));
    }
    panel.append(progress);
    return;
  }
  if (item.progress === "failed") {
    panel.append(el("p", item.error), button("Regenerate", () => contentAction(() => reviseContent(item)), "primary"));
    return;
  }
  const videos = el("div", undefined, "content-videos");
  for (const ratio of item.formats) {
    const result = readyJobs.get(item.render_job_ids[ratio]);
    if (!result) continue;
    const video = el("video");
    video.controls = video.playsInline = true;
    video.preload = "metadata";
    video.src = mediaURL(result.video_key);
    video.poster = mediaURL(result.thumbnail_key);
    video.setAttribute("aria-label", ratio + " video");
    videos.append(append(el("figure"), video, el("figcaption", ratio + " · " + result.duration + "s")));
  }
  panel.append(videos);
  const copy = el("section", undefined, "content-captions");
  for (const [key, label] of [["caption_long", "Long caption"], ["caption_short", "Short caption"]]) {
    const value = item.captions?.[key];
    if (!value) continue;
    const field = el("textarea");
    field.value = value;
    field.readOnly = true;
    field.rows = key === "caption_long" ? 8 : 4;
    const status = el("output");
    status.setAttribute("aria-live", "polite");
    const copyButton = button("Copy", async () => {
      try {
        await navigator.clipboard.writeText(value);
        status.textContent = "Copied";
      } catch {
        field.focus();
        field.select();
        status.textContent = "Caption selected. Use your device’s copy command.";
      }
    });
    copyButton.setAttribute("aria-label", "Copy " + label.toLowerCase());
    append(copy, labeledControl(label, field), copyButton, status);
  }
  if (item.status === "draft") {
    copy.append(button("Rewrite caption", () => contentAction(async () => {
      state.content_items[item.id] = await api("/api/content/rewrite-caption", { id: item.id });
      refreshContentResult();
    })));
  }
  if (copy.childElementCount) panel.append(copy);
  const actions = el("div", undefined, "content-actions");
  const changeBox = el("input");
  changeBox.type = "text";
  changeBox.maxLength = 500;
  changeBox.placeholder = "Make it shorter";
  changeBox.required = true;
  const changeForm = el("form", undefined, "content-change");
  const changeLabel = labeledControl("What would you like to change?", changeBox);
  changeLabel.hidden = true;
  const changeButton = el("button", "Change it");
  changeButton.setAttribute("aria-expanded", "false");
  append(changeForm, changeLabel, changeButton);
  changeForm.onsubmit = event => {
    event.preventDefault();
    const change = changeBox.value.trim();
    if (change) contentAction(() => reviseContent(item, change));
  };
  changeButton.type = "button";
  changeButton.onclick = () => {
    changeLabel.hidden = false;
    changeButton.setAttribute("aria-expanded", "true");
    changeButton.textContent = "Apply change";
    changeButton.type = "submit";
    changeButton.onclick = null;
    changeBox.focus();
  };
  const approve = button("Approve", () => contentAction(async () => {
    state.content_items[item.id] = await api("/api/content/approve", { id: item.id });
    if (screen !== "content-result") return;
    if (state.queue_version) go("content-queue");
    else refreshContentResult();
  }), "primary");
  approve.hidden = item.status !== "draft";
  append(actions, button("Regenerate", () => contentAction(() => reviseContent(item))), changeForm, approve);
  panel.append(actions, queueReceipt(item));
}

function renderContentScreen() {
  if (screen === "content-queue") {
    const panel = el("section");
    panel.id = "content-queue";
    app.append(panel);
    return refreshQueue();
  }
  if (screen === "content-templates") return append(app, heading("1. Pick a template", "Choose a story for your photos."), contentGallery());
  if (screen === "content-details") return contentDetails();
  if (screen === "content-formats") return contentFormats();
  if (screen === "content-result") {
    const panel = el("section");
    panel.id = "content-result";
    panel.setAttribute("aria-live", "polite");
    app.append(panel);
    return refreshContentResult();
  }
  append(app, heading("Settings", "Choose which editing tools appear in your workspace."));
  contentCheck(app, "Show Advanced edit", Boolean(state.settings?.advanced_editor), value => contentAction(async () => {
    try { state.settings = await api("/api/settings", { advanced_editor: value }); }
    finally { if (screen === "settings") render(); }
  }));
}
let queueMonth = new Date();
let queueDay = "";

function queueDateKey(date) {
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(
    part => String(part).padStart(2, "0")).join("-");
}

function queueTitle(item) {
  return item.creative_plan?.title || starterTemplates.find(row => row.id === item.template)?.name || "Untitled video";
}

function queueReceipt(item) {
  const receipt = el("div", undefined, "queue-receipt");
  if (item.post_id) {
    const publisher = item.publisher === "mock" ? "Mock publisher" : item.publisher === "sheet" ? "Google Sheet" : "Webhook";
    receipt.append(el("small", [item.post_id, publisher].join(" · ")));
  }
  if (item.post_error) receipt.append(el("p", item.post_error));
  const resultList = el("ul");
  for (const platform of item.platforms || []) {
    const result = item.post_results?.[platform];
    const status = contentStatuses[result?.status] || (item.schedule_at ? "Scheduled" : "");
    resultList.append(el("li", [platform, status, result?.error].filter(Boolean).join(" · ")));
  }
  if (resultList.children.length) receipt.append(resultList);
  return receipt;
}

function queueCalendar(items, invalidate) {
  const calendar = el("section", undefined, "queue-calendar");
  calendar.setAttribute("aria-label", "Scheduled posts calendar");
  const year = queueMonth.getFullYear();
  const month = queueMonth.getMonth();
  const first = new Date(year, month, 1);
  const move = offset => {
    queueMonth = new Date(year, month + offset, 1);
    queueDay = "";
    invalidate();
  };
  const toolbar = el("div", undefined, "queue-toolbar");
  append(toolbar, button("Previous month", () => move(-1), "quiet"),
    el("h2", first.toLocaleDateString(undefined, { month: "long", year: "numeric" })),
    button("Next month", () => move(1), "quiet"));
  const table = el("table");
  const header = el("tr");
  for (let day = 0; day < 7; day++) {
    const label = new Date(2024, 0, day + 1).toLocaleDateString(undefined, { weekday: "short" });
    const column = el("th", label);
    column.scope = "col";
    header.append(column);
  }
  table.createTHead().append(header);
  const body = table.createTBody();
  const counts = new Map();
  for (const item of items) {
    if (!item.schedule_at) continue;
    const key = queueDateKey(new Date(item.schedule_at));
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const start = (first.getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  for (let week = 0; week < Math.ceil((start + days) / 7); week++) {
    const row = body.insertRow();
    for (let weekday = 0; weekday < 7; weekday++) {
      const cell = row.insertCell();
      const day = week * 7 + weekday - start + 1;
      if (day < 1 || day > days) continue;
      const date = new Date(year, month, day);
      const key = queueDateKey(date);
      const count = counts.get(key) || 0;
      const control = button(String(day), () => {
        queueDay = queueDay === key ? "" : key;
        invalidate();
      }, "quiet queue-day");
      control.setAttribute("aria-label", date.toLocaleDateString() + ", " + count + (count === 1 ? " post" : " posts"));
      control.setAttribute("aria-pressed", String(queueDay === key));
      if (count) control.append(el("small", String(count)));
      cell.append(control);
    }
  }
  append(calendar, toolbar, table);
  return calendar;
}

function queueSchedule(item, options, submit) {
  const details = el("details");
  const caption = item.status === "draft" ? "Approve and schedule"
    : item.status === "scheduled" ? "Reschedule" : "Schedule";
  details.append(el("summary", caption));
  if (!options || options.error) {
    details.append(el("p", options?.error || "Choose an available brand profile."));
    return details;
  }
  const form = el("form", undefined, "queue-schedule");
  const date = el("input");
  date.type = "datetime-local";
  date.required = true;
  const schedule = item.schedule_at ? new Date(item.schedule_at) : new Date(Date.now() + 120000);
  const hour = String(schedule.getHours()).padStart(2, "0");
  const minute = String(schedule.getMinutes()).padStart(2, "0");
  date.value = queueDateKey(schedule) + "T" + hour + ":" + minute;
  form.append(labeledControl("Schedule time (local)", date));
  const group = el("fieldset");
  group.append(el("legend", "Platforms"));
  const chosen = new Set(item.platforms || options.platforms);
  const supported = options.publisher === "sheet" ? options.platforms : ["FB", "IG", "TikTok", "LinkedIn", "X", "Threads"];
  for (const platform of supported) {
    const input = contentCheck(group, platform, chosen.has(platform), checked => {
      if (checked) chosen.add(platform);
      else chosen.delete(platform);
    });
    input.disabled = options.publisher === "sheet";
  }
  const save = el("button", caption, "primary");
  save.type = "submit";
  append(form, group, save);
  form.onsubmit = event => {
    event.preventDefault();
    const time = new Date(date.value);
    if (!Number.isFinite(time.getTime())) return toast("Choose a valid schedule time.");
    submit("schedule", { schedule_at: time.toISOString(), platforms: [...chosen], approve: item.status === "draft" });
  };
  details.append(form);
  return details;
}

function refreshQueue() {
  const panel = $("content-queue");
  if (!panel || contentBusy) return;
  const items = Object.values(state.content_items || {}).reverse();
  const options = state.publishing_options || {};
  const signature = JSON.stringify([
    items.map(item => [item.id, item.status, item.progress, item.schedule_at, item.post_attempts,
      item.post_results, item.post_error, item.creative_plan?.title]),
    options, queueDateKey(queueMonth), queueDay,
  ]);
  if (panel.dataset.signature === signature) return;
  // Keep unfinished schedule edits when a different post changes during a poll.
  if (panel.querySelector("details[open]")?.contains(document.activeElement)) return;
  const invalidate = () => {
    panel.dataset.signature = "";
    refreshQueue();
  };
  panel.dataset.signature = signature;
  panel.replaceChildren();
  append(panel, heading("Queue", "Review, schedule and track posts."), queueCalendar(items, invalidate));
  const visible = queueDay ? items.filter(item =>
    item.schedule_at && queueDateKey(new Date(item.schedule_at)) === queueDay) : items;
  const toolbar = el("div", undefined, "queue-toolbar");
  toolbar.append(el("h2", queueDay || "All content"));
  if (queueDay) toolbar.append(button("Show all content", () => { queueDay = ""; invalidate(); }, "quiet"));
  panel.append(toolbar);
  if (!visible.length) panel.append(el("p", queueDay ? "No posts scheduled for this day." : "Create a video to start your queue."));
  for (const item of visible) {
    const card = el("article", undefined, "queue-card");
    const open = button(queueTitle(item), () => showContent(item.id), "quiet");
    const meta = [state.brand_kits[item.workspace_id]?.profile?.business_name, contentStatus(item)];
    if (item.schedule_at) meta.push(new Date(item.schedule_at).toLocaleString());
    append(card, open, el("p", meta.filter(Boolean).join(" · ")), queueReceipt(item));
    const change = (action, payload = {}) => contentAction(async () => {
      const changed = await api("/api/queue/" + action, { id: item.id, ...payload });
      if (action === "delete") delete state.content_items[item.id];
      else state.content_items[item.id] = changed;
      panel.querySelectorAll("details[open]").forEach(details => { details.open = false; });
    });
    const actions = el("div", undefined, "queue-actions");
    if (item.progress === "ready" && ["draft", "approved", "scheduled"].includes(item.status) && !item.post_attempts) {
      if (item.status === "draft") {
        actions.append(button("Approve", () => contentAction(async () => {
          state.content_items[item.id] = await api("/api/content/approve", { id: item.id });
        }), "quiet"));
      }
      if (item.campaign && !item.delivery_copy && !item.post_id) {
        actions.append(button("Approve planned times", () => change("schedule", {approve: true, planned: true})));
      }
      actions.append(queueSchedule(item, options[item.workspace_id], change));
      if (item.status === "scheduled") actions.append(button("Unschedule", () => change("unschedule"), "quiet"));
    }
    if (["ready", "failed"].includes(item.progress)
        && (!item.post_attempts || ["posted", "failed"].includes(item.status))) {
      actions.append(button("Delete", () => {
        if (window.confirm("Delete this item from the queue?")) change("delete");
      }, "quiet"));
    }
    append(card, actions);
    panel.append(card);
  }
}
