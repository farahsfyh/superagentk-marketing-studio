# Local editor and render contracts

Run from the repository root with Python 3.10, Pillow, FFmpeg and FFprobe. See [local setup](../editor/LOCAL_DEMO.md) for installation and [transcription requirements](../editor/transcription-requirements.txt) for the optional speech runtime.

```powershell
python -m editor.local
python -m unittest discover -s editor/tests
```

On Windows, set `EDITOR_TEST_FONT` to an installed TTF such as `C:/Windows/Fonts/arial.ttf` for the legacy media integration tests.

The default address is `http://127.0.0.1:8765`. Pass `--ffmpeg` and `--ffprobe` if the executables are off PATH. Use `--port` and `--data` to start an isolated instance alongside an active session. The loopback server serves `editor/local_ui/index.html`, `app.js`, `brand-profile.js` `content.js` and `style.css` directly.

## Local API

Every route is dispatched in `editor/local.py:handler`. POST requires `X-Editor-Request: 1` and a same-origin request if the browser supplies an Origin. GET and POST check the loopback Host header.

| Method and path | Handler and result |
| --- | --- |
| GET `/api/catalog` | Seven starter recipes with public input and photo requirements, formats and available sample previews. |
| GET `/api/catalog/advanced` | Six manual editor layouts plus modes, palettes, available fonts and transcription languages. |
| GET `/api/state` | `Handler.do_GET` returns the persisted state under the demo lock. This is how clients read job and transcription progress. |
| POST `/api/assets?name=…&role=logo` | `Handler.do_POST` accepts raw file bytes and records the upload after metadata and derivative preparation. The role is optional. |
| POST `/api/projects` | `Demo.save_project(draft)` saves the draft by ID. |
| POST `/api/brand-kits` | `Demo.save_brand_kit({name, draft})` validates and saves brand details and style settings. |
| POST `/api/brand-profiles` | `Demo.save_brand_profile({workspace_id?, profile})` creates or edits a profile. Send `{example: true}` to load the optional AITraining2U example. |
| POST `/api/timeline` | `compile_timeline(draft, assets, for_export=False)` returns a browser preview timeline. |
| POST `/api/exports` | `Demo.export({draft, consent})` saves the draft, compiles the export timeline and returns a job. |
| POST `/api/previews` | `Demo.submit(plan)` validates a legacy segment plan and returns one preview job per selected format. |
| POST `/api/content` | Queue generation with `workspace_id`, `template`, `inputs`, `asset_keys`, optional `auto_select`, `formats` and `permission: true`. Send `{id}` for a variation, or `{id, change}` for a revision. Returns the new ContentItem. |
| POST `/api/content/rewrite-caption` | Replaces the post copy on a ready draft using its saved story and brand snapshot. Returns the updated ContentItem. |
| POST `/api/content/approve` | `{id}` records local approval after all formats render. |
| POST `/api/settings` | `{advanced_editor: boolean}` sets visibility of the manual editor link. |
| POST `/api/transcriptions` | `Demo.start_transcription({key, language, in?, out?})` queues local speech recognition for the selected source range. |

`GET /media/<key>` serves registered uploads and their listed browser derivatives, job output files and installed template previews. It supports single byte-range requests. `GET /fonts/<id>` serves an available system font selected by the catalog's ID.

## Catalog and persistence

`editor.template_recipes.load_recipes()` validates one schema-version-2 JSON file per template. The private starter recipes live in [templates/recipes](../templates/recipes), outside the legacy server’s unfiltered JSON scan. The prompt-free Advanced layouts live directly in [templates](../templates). `editor.timeline.recipes()` selects the six Advanced layouts by audience and uses their original media, mode, duration and styling fields. Existing saved drafts keep their template IDs, and the compiled timeline stays at version 1. The recipe upgrade requires no local state migration.

Generation code can call `fill_prompt(template, brand_context, inputs, photo_descriptions)`. It checks the required inputs and photo count and expands `{{brand.*}}`, `{{inputs.*}}` and `{{photos}}` as JSON data. Both public catalogs remove `prompt` and `caption_prompt` before returning recipes.

`Demo.template_catalog()` adds `preview.video` and `preview.poster` URLs when both registered files exist. Event recap can use the installed `class-recap` example until a dedicated `event-recap` pair is available. Unavailable starter samples display “Preview coming soon”. Use the optional `--template-previews` flag to install MP4/JPG pairs from a local folder.

`Demo` stores metadata in `<data>/state.json`, with `--data` defaulting to `.editor-local`. `Demo.save()` writes a temporary file and replaces the record. The root contains the following records and files.

| Record | Contents |
| --- | --- |
| `projects` | Drafts keyed by project ID, including draft transcripts and corrections. |
| `assets` | Array of upload records. Originals and prepared derivatives live below `<data>/local/assets/`. |
| `brand_kits` | Records keyed by kit ID, each with ID, name, validated `brand`, selected style `settings` and a reusable `profile`. |
| `jobs` | Array of job records, each holding a compiled `timeline` or a legacy `plan` and format. Ready jobs hold output keys under `local/outputs/`. |
| `transcriptions` | Task records keyed by ID with source key, language, trim range, status and result or error. |
| `template_previews` | Optional mapping from template ID to MP4/JPG keys below `local/template-previews/`. |

On startup, `migrate_brand_profiles` adds `brand_profile_version: 1` and backfills each existing kit's `profile` from its explicit brand and style values. Legacy fields and profile IDs are preserved. An internal kit label never becomes a business name. Approval defaults to review. The AITraining2U example is opt-in, and its HRDC claim is user-provided context. Generation should read filled facts through `Demo.brand_context(workspace_id)`, using the kit ID as the workspace ID.

`Demo.export` reuses equivalent nonfailed jobs and assigns a new version when there is no equivalent nonfailed job for that project. The legacy preview path deduplicates by project and plan version and requires identical content for reuse. `Demo.run` uses one in-process executor thread for both render paths. It creates temporary scratch space and invokes FFmpeg and FFprobe through synchronous subprocess calls. The local job transitions from `queued` to `rendering` to `ready_for_review` or `failed`. A separate single-thread executor extracts audio and runs transcription; progress runs through `queued`, `extracting`, `loading_model`, `transcribing`, then `ready` or `failed`. Startup marks interrupted jobs as failed. The local executor does not replay persisted jobs. The hosted PostgreSQL and Drive workers are separate.

## Template export timeline

Director photo stories can include `story_cards: [{start, end}]` to clear the
photo during opening and closing cards. Showcase tour adds
`website_qr: {url, start, end}` only when the brand supplied a website. The worker
draws its QR from that exact HTTP(S) URL, with a quiet border and integral module
scaling; it does not fetch the destination. Chinese stories use an installed CJK
font instead of built-in Latin fonts; an explicitly uploaded font is retained.

`editor.timeline.compile_timeline(draft, assets, for_export=True)` is the validation and compilation boundary. Use it to turn a template choice, ordered asset references, optional trims and text, style and transcript data into a timeline. `Demo.export` separately enforces confirmation for media and applicable brand details, music and uploaded fonts. It accepts a draft and consent, while the worker consumes the resulting timeline.

The complete [example timeline](render-timeline.example.json) comes from a saved local export job. Project and clip identifiers, asset keys and text were replaced with placeholders. The fixture includes the actual field structure, timings and format. The referenced asset is a placeholder. The unittest reconstructs the draft with synthetic asset metadata and checks that the compiler emits the same JSON.

| Object | Fields and meanings |
| --- | --- |
| Timeline | `schema_version: 1`, `project_id`, `name`, `template`, `mode`, `duration` in seconds, `ratio`, integer `width` and `height`, `style`, and `tracks`. Each timeline has one ratio. |
| `style` | `palette` with `id`, `name`, `background`, `text`, `accent`. The style also includes `font`, `caption_font`, `caption_highlight`, `brand` with `name`, `website`, `cta`, nullable `logo` and `logo_original` storage keys, `logo_size`, `logo_opacity`, `logo_corner`, `text_style`, `text_preset`, `font_scale`, `font_weight`, `text_shadow`. Font values are available system font IDs or uploaded font keys. |
| `tracks.video[]`, `tracks.image[]` | Each item has `id`, `key`, `kind`, timeline `start` and `duration`, source `in` and `out`, boolean `audio`, `transition: {type, seconds}`, `effects` array and `caption` string. Optional `render_key` selects a prepared source. Interview video may add `interview`, `focus_x` and `focus_y`. Interview cards have `kind: "card"` and `key: null` on the image track. |
| `tracks.text[]` | Each row has `text`, timeline `start` and `end`, `position`, and optional `highlight`. Regular templates use `title`, `cta`, `footer` and `timed-caption`. Interview rendering adds `poster`, `question`, `speaker`, `caption` and `endcard`. The renderer also turns per-clip caption strings into overlays. |
| `tracks.audio[]` | Zero or one compiled music row with `key`, `start`, `duration`, `volume`, `duck` and `loop`. The renderer loops and trims music to the timeline duration. |
| Interview-only timeline fields | `interview: true`, `attribution`, `verification` with `transcripts`, `caption_timing`, `automatic_asr`, `render_retranscription`, and strings `captions_srt`, `social_caption`. |

All track arrays are present even when empty. Valid dimensions are 1080×1920, 1080×1350, 1080×1080 and 1920×1080. Standard templates distribute slots on 30 fps boundaries and account for transition overlap. Source trim times are separate from slot duration. Short clips may hold their final frame and pad audio to fill the slot. Timed source captions map onto the output clock and are clipped to the visible source and slot.

`editor.timeline_render.render_timeline(timeline, store, root, quality='export')` resolves media through `store.path(key)` and writes `output.mp4` and `thumbnail.jpg` in scratch. `quality='preview'` lowers the resolution for engine callers. The browser timeline preview is drawn by JavaScript. The renderer verifies duration within 0.12 seconds, exact output dimensions and an audio stream, then returns `path`, `thumbnail`, `duration`, `width`, `height`, `checksum`, `review_required`, `verification`, `social_caption` and `captions_srt`. `Demo.run` publishes the two files, checks the saved checksums and persists storage keys in place of scratch paths.

## Legacy segment plan

The older `/api/previews` path validates a plan with `editor.plan.validate(plan)`, then invokes `editor.module.render_preview(plan, format_name, store, scratch, job_id)` for each requested format. That adapter downloads the assets and calls `editor.render.render(plan, files, directory, format_name, quality='preview')`. The same engine also supports the separate hosted worker flow. Its checked-in [example segment plan](../editor/example-plan.json) uses an example workspace. The local route requires `workspace_id: "local"` and references to uploaded local footage, font and logo.

The plan requires `workspace_id`, `project_id`, positive integer `version`, `template` (`interview_reel`, `session_interview`, `event_recap` or `ad_cutdown`), unique selected `formats`, `target_seconds` (up to 95), `title`, `cta`, `style`, `clips` and ordered `segments`. Style requires three hex colours (`background`, `text`, `accent`), `font_key`, true `font_licensed` and `logo_key`. Clips are keyed by ID and require `original_key`.

Each segment requires `clip`, source `in` and `out`, `role` (`ask`, `answer`, `session` or `broll`), true `pause_checked` and a `people` list. The optional plan-level `people` map contains confirmed and consenting people. An optional segment `name_card` must reference a visible person with a name, title and company. Optional `audio` defaults to `speech` and can be `mute`. Optional `frame` defaults to `fit` and can be `center_crop`. Optional `captions` are ordered `{start, end, text}` rows timed relative to each segment. The edit duration includes a two-second title card and three-second end card. This engine returns the `checks` map with `plan`, `duration`, `format`, `audio_stream` and `checksum`.

## Director photo stories

Call `demo.director.generate_plan(workspace_id, template_id, inputs, asset_keys, format)` in the local Python process. It returns a version-1 timeline for `render_timeline` with two extra fields. `creative_plan` keeps the accepted scene order, 30 fps output time ranges, copy, language and music mood. `generation` records the source, text attempts and photo description statuses. This method only generates the plan. The editor's regular export and approval flow stays in place.

The Director validates selected uploaded photos and required recipe inputs before calling providers. It allows complete lines of supplied copy and prewritten neutral labels in Malay, English and Chinese. This preserves product names and prevents invented business facts. Provider output can vary the selection, order and timing subject to the recipe rules. Unusable output gets one retry with validation feedback. The rule-based fallback uses the same checks. The renderer puts photos and copy in separate areas and overlays the supplied brand logo using the existing logo pipeline. If a Chinese profile has no configured font, the renderer uses the installed `cjk` system font when available. Install it or set a suitable brand font for Chinese text. The timeline retains the recipe's music mood for music selection in a later stage.

### Provider settings

Both roles default to Mock. Set the TEXT and VISION roles independently in the server process environment. Use a model that supports JSON Schema for TEXT and one that also supports image input for VISION.

| Environment variable | Value |
| --- | --- |
| `AUTOPILOT_TEXT_PROVIDER`, `AUTOPILOT_VISION_PROVIDER` | `mock`, `openai`, `anthropic` or `gemini` |
| `AUTOPILOT_TEXT_MODEL`, `AUTOPILOT_VISION_MODEL` | Model ID for a selected remote provider |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` | Credential for the selected provider |
| `AUTOPILOT_WORKSPACE_CAP_USD` | Cumulative estimated USD cap, applied independently to each workspace. Defaults to zero. |
| `AUTOPILOT_TEXT_CALL_ESTIMATE_USD`, `AUTOPILOT_VISION_CALL_ESTIMATE_USD` | Conservative estimated USD per remote request. Must be positive to enable paid calls for that role. |

The same cap and role estimates apply to all workspaces on the local server. Set conservative estimates for the selected models, including image tokens and maximum output. This is an estimated-spend cap based on operator configuration. The provider invoice remains the authority for actual spend. Each attempt reserves its estimate before issuing a request, and retries reserve separately. An interrupted or timed-out request keeps its reservation because its billing outcome is unknown. Mock calls record zero tokens and zero cost.

On first use the Director creates `<data>/director.sqlite3` and migrates it from version 0 to version 1. The database holds photo descriptions by asset key and a usage ledger with workspace, provider, model, purpose, UTC time, status, tokens when available and estimated cost in millionths of one USD. The existing `state.json` requires no conversion. Keep the database private alongside the editor data. Successful Mock descriptions are cached too. Changing vision providers applies to photos that have yet to be described. A remote vision adapter sends resized JPEG photo data to the selected provider. A remote text adapter sends the filled recipe, relevant approved copy and photo descriptions.

The adapters follow the official structured-output contracts for [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [Anthropic Messages](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) and [Gemini generateContent](https://ai.google.dev/api/generate-content).

## ContentItem workflow

`migrate_content` sets `content_version: 1` on legacy state, adds
`content_items` keyed by ID, and defaults `settings.advanced_editor` to false.
Startup marks interrupted content attempts and render jobs as failed.

Each item carries `id`, `workspace_id`, `template`, `inputs`, `asset_keys`,
`formats`, `creative_plan`, `render_job_ids` keyed by ratio, `captions`,
`status`, and `created_at`. Additional fields track `parent_id`, requested
`change`, a snapshot of supplied brand facts, generation metadata and
`progress` (queued, writing, rendering, ready, or failed). Creation starts as
a draft. Approval records `approved_at` and changes status to approved.
The queue adds scheduled, submitted, posted and failed states. See the
[publishing contract](publishing.md) for scheduling and receipt handling.
Captions starts as an empty object.

The local executor calls the Director once per attempt and compiles its
validated plan for the remaining requested ratios. It renders the same plan
through the existing full-resolution timeline worker and saves independent
job IDs. A failed format marks the attempt failed and blocks approval.
Regeneration and revision create a child item with its own exports. A shorter
revision may go below the recipe's first-draft duration range while retaining
each photo, at least one second per scene and at least five seconds overall.


## Captions and audio

A new ContentItem stores `captions.caption_long` and `captions.caption_short` before
rendering. The caption recipe is private. The text adapter can select and order
approved wording from the accepted plan and the user's inputs. CTA, URL and
hashtags are added by the server. The selected text adapter uses the existing
ledger, text call estimate and workspace cap. If that adapter is unavailable,
captions use the grounded local default. Draft rewrites keep the same video jobs
and brand snapshot. Approve the finished copy to lock it with the video.

Content migration v2 initializes `last_content_music` and fills any missing
`captions` containers. Older exports are preserved. An older draft can use
Rewrite caption to add copy, or Regenerate to produce an export with music.
Each new story selects one original CC0 loop for all its formats. The last
selection is recorded per workspace. The timeline mixes and ducks the loop
against speech, then measures and normalizes the finished mix to about
-14 LUFS. See [music provenance](../music/README.md).

The starter recipes ship with narration off. For a recipe that enables
`voiceover`, the local renderer synthesizes scene headlines without cutting
speech and displays each spoken headline for its audio duration. Mock emits
timing tones, with no audio service or key required. To synthesize speech on
Windows, set `AUTOPILOT_TTS_PROVIDER=windows` and install a System.Speech
desktop voice for the requested language. The local adapter uses no paid API.
The renderer rejects speech that exceeds a scene instead of truncating it.
