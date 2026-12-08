function creatingContent() {
  return typeof returnToCreation !== "undefined" && returnToCreation;
}

const profileLanguages = [["ms", "Malay"], ["en", "English"], ["zh", "Chinese"]];
const profileTags = ["product", "team", "event", "location", "customer"];

function rememberProfileOnboarding() {
  profileOnboarding = false;
  localStorage.setItem("brand-profile-onboarding-seen", "1");
}

function brandProfileScreen() {
  const kits = state.brand_kits || {};
  const kit = kits[profileWorkspaceId];
  const profile = structuredClone(kit?.profile || {});
  const form = el("form", undefined, "profile-form");
  const fields = el("fieldset", undefined, "profile-fields");
  form.append(fields);
  app.append(el("h1", profileOnboarding ? "Set up your brand profile" : "Brand profile"), form);

  function action(label, handler, cls = "small") {
    const control = button(label, handler, cls);
    control.type = "button";
    return control;
  }

  function section(title) {
    const panel = el("section", undefined, "profile-panel");
    panel.append(el("h2", title));
    fields.append(panel);
    return panel;
  }

  function field(parent, label, control) {
    parent.append(append(el("label", undefined, "profile-field"), el("span", label), control));
    return control;
  }

  function input(parent, label, obj, key, limit, placeholder = "") {
    const control = field(parent, label, el("input"));
    control.value = obj[key] || "";
    control.maxLength = limit;
    control.placeholder = placeholder;
    control.addEventListener("input", () => { obj[key] = control.value; });
    return control;
  }

  function select(parent, label, options, value, change) {
    const control = field(parent, label, el("select"));
    for (const [id, name] of options) {
      const option = el("option", name);
      option.value = id;
      control.append(option);
    }
    control.value = value || "";
    control.onchange = () => change(control.value);
    return control;
  }

  async function saveProfile(payload) {
    fields.disabled = true;
    try {
      const result = await api("/api/brand-profiles", payload);
      (state.brand_kits ||= {})[result.id] = result;
      rememberProfileOnboarding();
      if (form.isConnected) {
        profileWorkspaceId = result.id;
        if (creatingContent()) {
          returnToCreation = false;
          creation.workspace = result.id;
          goBack();
        } else render();
      }
      toast("Brand profile saved.");
    } catch (error) {
      toast(error.message);
    } finally {
      fields.disabled = false;
    }
  }

  const selector = el("div", undefined, "profile-actions profile-toolbar");
  if (Object.keys(kits).length) {
    select(selector, "Profile", [["", "New profile"], ...Object.values(kits).map(saved => [saved.id, saved.name])],
      profileWorkspaceId, id => { profileWorkspaceId = id || null; render(); });
  }
  if (!kits["example-aitraining2u"]) {
    selector.append(action("Load AITraining2U example", () => saveProfile({example: true})));
  }
  if (profileOnboarding) {
    selector.append(action("Skip for now", () => { rememberProfileOnboarding(); go("home"); }));
  }
  fields.append(selector);

  const overview = section("Business details");
  overview.append(el("p","These defaults apply across the seven templates: your business facts, logo, colours, tone, language and call to action. Changes apply to new videos; saved videos and revisions keep their original profile snapshot.","muted"));
  const meter = el("progress");
  const hint = el("small");
  meter.setAttribute("aria-label", "Brand profile completeness");
  overview.append(append(el("div", undefined, "profile-completeness"), meter, hint));
  input(overview, "Business name", profile, "business_name", 100).required = true;
  input(overview, "One-line description", profile, "one_line_description", 300);
  input(overview, "Target audience", profile, "target_audience", 300);
  input(overview, "Location or areas served", profile, "areas_served", 300);

  const offers = section("Products or services");
  profile.products_or_services ||= [];
  const offerList = el("div", undefined, "profile-list");
  offers.append(offerList, action("Add product or service", () => {
    const offer = {};
    profile.products_or_services.push(offer);
    addOffer(offer);
    offerList.lastElementChild.querySelector("input").focus();
  }));

  function addOffer(offer) {
    const row = el("div", undefined, "profile-offer");
    input(row, "Product or service name", offer, "name", 120);
    input(row, "Short description", offer, "short_description", 300);
    input(row, "Price (optional)", offer, "price_optional", 100);
    row.append(action("Remove", () => {
      profile.products_or_services = profile.products_or_services.filter(item => item !== offer);
      row.remove();
    }));
    offerList.append(row);
  }
  profile.products_or_services.forEach(addOffer);

  const voice = section("Language and tone");
  let defaultLanguage = profile.languages?.[0] || "";
  const additional = new Set(profile.languages?.slice(1));
  const extraLanguages = new Map();
  const syncLanguages = () => {
    profile.languages = [defaultLanguage, ...additional].filter(Boolean);
    for (const [id, control] of extraLanguages) {
      control.disabled = id === defaultLanguage;
      control.checked = id !== defaultLanguage && additional.has(id);
    }
  };
  const languageSelect = select(voice, "Default language", [["", "Choose a language"], ...profileLanguages], defaultLanguage, value => {
    defaultLanguage = value;
    if (!value) additional.clear();
    additional.delete(value);
    syncLanguages();
  });
  const extras = append(el("div", undefined, "profile-chips"), el("span", "Additional languages"));
  for (const [id, label] of profileLanguages) {
    const check = el("input");
    check.type = "checkbox";
    check.onchange = () => {
      if (!defaultLanguage) defaultLanguage = id;
      else if (check.checked) additional.add(id);
      else additional.delete(id);
      languageSelect.value = defaultLanguage;
      syncLanguages();
    };
    extraLanguages.set(id, check);
    extras.append(append(el("label"), check, el("span", label)));
  }
  voice.append(extras);
  syncLanguages();
  select(voice, "Tone", [["", "Choose a tone"], ...["Friendly", "Professional", "Playful", "Premium", "Bold"]
    .map(tone => [tone.toLowerCase(), tone])], profile.tone, value => { profile.tone = value; });
  input(voice, "Default call to action", profile, "default_cta", 160);
  const hashtags = input(voice, "Hashtags", {value: profile.hashtags?.join(", ")}, "value", 600, "#brand, #topic");
  hashtags.addEventListener("input", () => { profile.hashtags = hashtags.value.split(/[\s,]+/).filter(Boolean); });
  const claims = field(voice, "Business claims (one per line)", el("textarea"));
  claims.value = profile.claims?.join("\n") || "";
  claims.oninput = () => { profile.claims = claims.value.split("\n").map(line => line.trim()).filter(Boolean); };

  const contact = section("Contact");
  profile.contact ||= {};
  for (const [key, label] of [["website", "Website"], ["whatsapp", "WhatsApp"], ["phone", "Phone"],
    ["email", "Email"], ["address", "Address"]]) {
    input(contact, label, profile.contact, key, 200);
  }

  const look = section("Logo and colours");
  const logoOptions = () => [["", "No logo"], ...state.assets.filter(asset => asset.kind === "logo" ||
    asset.key === profile.logo_asset_key).map(asset => [asset.key, asset.name])];
  const logo = select(look, "Logo", logoOptions(), profile.logo_asset_key, value => { profile.logo_asset_key = value; });
  const fontOptions = [...catalog.fonts.map(font => [font.id, font.name]),
    ...state.assets.filter(asset => asset.kind === "font").map(asset => [asset.key, asset.name])];
  look.append(el("p","Template styles control the fonts and animation. Your logo and brand colours are applied automatically.","muted"));
  if(state.settings?.advanced_editor)select(look, "Advanced editor font", [["", "Use template font"], ...fontOptions], profile.font_id, value => { profile.font_id = value; });
  profile.colours ||= {};
  for (const key of ["background", "text", "accent"]) {
    const colour = input(look, key[0].toUpperCase() + key.slice(1) + " colour", profile.colours, key, 7, "#10263d");
    colour.pattern = "#[0-9a-fA-F]{6}";
  }
  addUpload(look, "Upload logo", "logo", asset => {
    profile.logo_asset_key = asset.key;
    logo.add(new Option(asset.name, asset.key));
    logo.value = asset.key;
  });

  const photos = section("Photo library");
  const photoList = el("div", undefined, "profile-photo-list");
  profile.photo_library ||= [];
  addUpload(photos, "Upload photos to library", "photo", asset => {
    const photo = {asset_key: asset.key, tags: []};
    profile.photo_library.push(photo);
    addPhoto(photo, asset);
  });
  photos.append(photoList);

  function addUpload(panel, label, role, acceptAsset) {
    const picker = el("input");
    picker.type = "file";
    picker.accept = ".png,.jpg,.jpeg,.webp";
    picker.multiple = role === "photo";
    picker.hidden = true;
    picker.onchange = async () => {
      const files = [...picker.files];
      picker.value = "";
      if (!files.length) return;
      fields.disabled = true;
      const errors = [];
      for (const file of files) {
        try {
          acceptAsset(await uploadAsset(file, role));
        } catch (error) {
          errors.push(file.name + ": " + error.message);
        }
      }
      fields.disabled = false;
      updateMeter();
      toast(errors.length ? errors.join(" · ") : "Upload ready. Save the profile to keep your changes.");
    };
    panel.append(action(label, () => picker.click()), picker);
  }

  function addPhoto(photo, asset) {
    const row = el("article", undefined, "profile-photo");
    if (asset) {
      const image = el("img");
      image.src = mediaURL(asset.thumbnail || asset.key);
      image.alt = "";
      row.append(image);
    }
    const name = asset?.name || "Unavailable photo";
    row.append(el("strong", name));
    const chips = el("div", undefined, "profile-chips");
    for (const tag of profileTags) {
      const chip = action(tag, () => {
        photo.tags ||= [];
        photo.tags = photo.tags.includes(tag) ? photo.tags.filter(value => value !== tag) : [...photo.tags, tag];
        chip.setAttribute("aria-pressed", String(photo.tags.includes(tag)));
      });
      chip.setAttribute("aria-label", tag + " tag for " + name);
      chip.setAttribute("aria-pressed", String(photo.tags?.includes(tag) || false));
      chips.append(chip);
    }
    row.append(chips, action("Remove photo", () => {
      profile.photo_library = profile.photo_library.filter(item => item !== photo);
      row.remove();
      updateMeter();
    }));
    photoList.append(row);
  }
  for (const photo of profile.photo_library) {
    addPhoto(photo, state.assets.find(asset => asset.key === photo.asset_key));
  }

  const publishing = section("Publishing approval");
  select(publishing, "Approval rule", [["review", "Review before posting"], ["auto", "Allow automatic posting"]],
    profile.approval || "review", value => { profile.approval = value; });

  function updateMeter() {
    const checks = [
      [profile.business_name?.trim(), "Add your business name."],
      [profile.one_line_description?.trim(), "Add a short description of what your business does."],
      [profile.languages.length, "Choose the default language for posts."],
      [profile.default_cta?.trim(), "Add a call to action for your posts."],
    ];
    meter.max = checks.length;
    meter.value = checks.filter(([value]) => value).length;
    hint.textContent = checks.find(([value]) => !value)?.[1] || "Profile basics complete.";
  }
  updateMeter();
  form.addEventListener("input", updateMeter);
  form.addEventListener("change", updateMeter);
  fields.append(el("button", "Save brand profile", "primary"));
  form.onsubmit = event => {
    event.preventDefault();
    saveProfile({workspace_id: profileWorkspaceId, profile});
  };
}
