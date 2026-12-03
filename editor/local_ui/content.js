let creation = null;
let returnToCreation = false;
let resultId = null;
let contentBusy = false;
const contentStages = {
  queued: "Waiting to start", writing: "Writing the story…", rendering: "Rendering…",
};
const contentStatuses = {
  approved: "Approved", scheduled: "Scheduled", posted: "Posted", failed: "Failed",
};

function contentStatus(item) {
  return contentStatuses[item.status] || contentStages[item.progress] || "Ready for review";
}

function pickContentTemplate(template) {
  const kits = state.brand_kits || {};
  creation = {
    template, workspace: kits[profileWorkspaceId] ? profileWorkspaceId : Object.keys(kits)[0],
    inputs: {}, keys: [], automatic: false, formats: ["9:16"], permission: false,
  };
  go("content-details");
}

function contentGallery() {
  const grid = el("div", undefined, "template-grid");
  for (const template of starterTemplates) {
    const card = el("article", undefined, "card");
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
      card.append(video);
    }
    const body = el("div", undefined, "card-body");
    append(body, el("h3", template.name), el("p", template.description));
    if (!template.preview) body.append(el("small", "Sample unavailable", "content-sample-note"));
    body.append(button("Use " + template.name, () => pickContentTemplate(template)));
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
  if (!items.length) recent.append(el("p", "Your videos will appear here."));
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
  append(app, heading("Create content", "Turn your brand photos into a video."),
    button("Create content", () => go("content-templates"), "primary"));
  if (state.settings?.advanced_editor) {
    const advanced = el("a", "Advanced edit", "content-advanced");
    advanced.href = "#advanced-edit";
    advanced.onclick = (event) => { event.preventDefault(); go("advanced-home"); };
    app.append(advanced);
  }
  append(app, el("h2", "Templates", "section-head"), contentGallery(),
    el("h2", "Recent content", "section-head"));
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
  }
}

function contentDetails() {
  const draft = creation;
  const recipe = draft.template;
  const kits = state.brand_kits || {};
  append(app, heading("2. Add details and photos", recipe.name),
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
  const brand = el("select");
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
    form.append(labeledControl(field.label, input));
  }

  const { min, max } = recipe.photos;
  const library = kits[draft.workspace].profile.photo_library || [];
  const photos = el("fieldset", undefined, "content-photos");
  append(photos, el("legend", "Photos"), el("p", min === max ? "Choose " + min + " photos."
    : "Choose " + min + " to " + max + " photos."));
  const upload = el("input");
  upload.type = "file";
  upload.accept = ".jpg,.jpeg,.png,.webp";
  upload.multiple = true;
  upload.disabled = draft.automatic;
  upload.setAttribute("aria-label", "Upload photos");
  upload.onchange = () => {
    const files = [...upload.files];
    upload.disabled = true;
    return contentAction(async () => {
      const failures = [];
      const batch = files.slice(0, Math.max(0, max - draft.keys.length));
      for (const file of batch) {
        try { draft.keys.push((await uploadAsset(file, "photo")).key); }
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
  contentCheck(photos, "I have permission to use these photos and show the people in them.", draft.permission,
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
  for (const [ratio, label] of [["9:16", "Vertical (9:16)"], ["1:1", "Square (1:1)"], ["16:9", "Landscape (16:9)"]]) {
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
  const signature = JSON.stringify([item.id, item.status, item.progress, item.error, readyJobs.size, item.captions]);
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
  const approve = button(item.status === "approved" ? "Approved" : "Approve", () => contentAction(async () => {
    state.content_items[item.id] = await api("/api/content/approve", { id: item.id });
    refreshContentResult();
  }), "primary");
  approve.disabled = item.status !== "draft";
  append(actions, button("Regenerate", () => contentAction(() => reviseContent(item))), changeForm, approve);
  panel.append(actions);
}

function renderContentScreen() {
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
