# Brand Video Studio - local app

Run from the repository root:

```powershell
python -m pip install Pillow "qrcode>=8.2,<9"
python -m pip install -r editor/reel-requirements.txt
python -m editor.local --ffmpeg C:/tools/ffmpeg.exe --ffprobe C:/tools/ffprobe.exe
```

Or omit executable flags if FFmpeg and FFprobe are on PATH. Open
http://127.0.0.1:8765. No Streamlit, Google OAuth credentials, password or paid
video API is required. Keep the server on loopback; it is a single-user local
pilot, not an authenticated public service.

## Create content

1. Open **Create content** and pick a template. An installed sample plays muted
   on hover or keyboard focus.
2. Pick a brand profile or create one on first use. Fill in the template
   fields, then upload photos or pick them from the profile's photo library.
   **Let AI choose** ranks library photos by the template's preferred tags.
3. Choose vertical, square, or landscape video and select **Generate**. The
   local background worker writes one story and renders each requested size.
   **Recent content** shows its progress and lets you reopen it.

Choose **Approve** to record a local approval once every size has rendered.
**Regenerate** and **Change it** create separate drafts and preserve approved
videos. Mock supports shorter cuts, explicit language changes, and leading
with an existing price. Full-size renders can take several minutes, depending
on the template, chosen formats, and the machine. Social captions, scheduling,
and publishing are upcoming.

There are no new dependencies for this workflow. Restart the local server
when existing jobs have finished, using the same port and data directory.
On startup the v1 content migration adds an empty content store and an
Advanced edit setting. It preserves existing projects and template previews.

## Advanced edit

Enable **Show Advanced edit** in **Settings** to open the manual editor from
Home. The existing drafts, interview tools and transcription remain available
there.

1. Start a video or choose an inspiration card on Home.
2. Add JPG/PNG/WebP photos and MP4/MOV clips. Files receive local thumbnails;
   new video uploads get low-resolution browser proxies. HDR PQ/HLG clips are
   automatically tone-mapped to an SDR working copy for preview and export;
   originals are retained unchanged. Remove or reorder
   project media without deleting the original upload.
3. Choose Mix & match, With song, or (when videos are present) Soft background
   music. Photo-only projects never show the soft music mode.
4. Choose a compatible template. Six recipes live in `/templates`: Photo dump
   beat, Class recap, Testimonial clean, Promo countdown, Story slideshow and
   Cinematic. Filter by pace or music mood.
Each template card has separate **Preview template** and **Use template** actions.
Preview plays silently on compatible media already on this computer, lists its
actual effects, and can jump directly to a transition. Back returns to the prior
project without changing it; Use applies the template while retaining media and
text. With one media item, the preview explains why there is no transition.

5. Watch the live canvas preview, scrub it, add title/CTA/scene text, choose one
   of ten colour themes and six locally installed font choices, or upload a
   font/logo/music track. Swapping templates preserves media, user text and
   source trims. Opening a template initially suggests its length; changing the
   look inside the editor keeps the current length. Undo restores prior edits.
6. Choose a size in Style or Export: 9:16 (1080x1920), 4:5 (1080x1350),
   1:1 (1080x1080), or 16:9 (1920x1080). Export an MP4 from original media.
   Switching ratio resizes the live preview and recalculates the centre crop,
   text safe areas and logo placement; media, trims and text stay intact. Permission checks are required
   here, with red asterisks, rather than during creative editing. Music modes
   require an uploaded track and permission. Full-quality rendering runs in a
   background worker with queued/rendering/failed/ready states and downloads.

Short selected video sections hold their final frame to fill template slots;
source audio pads with silence. In song mode original audio is muted. Soft
music mode retains original voices and sidechain-ducks the uploaded music in
FFmpeg. The browser uses a quiet music bed as a layout preview; exact ducking,
resampling, colour conversion and text rasterization are checked in the final
export. Centre-cropping is manual-review framing, not face tracking.

Templates only cut, transition, zoom, grade, overlay and mix supplied media.
There is no AI video generation. Photo dump beat currently uses evenly timed
cuts; **automatic beat detection belongs to Phase 2**. Do not interpret template
names as a claim that beat detection, silence cutting, countdown numerals or
word-by-word captions are implemented. Effects in this phase are cut, fade,
slide, photo/video push-in and warm/mono grade; the broader effect library is
later work.

## Storage and compatibility

`.editor-local/state.json` keeps assets, drafts, immutable export timelines and
job history. Outputs and originals live below the same local folder. Back it up
manually. An interrupted render becomes failed on restart; exporting again
creates a fresh attempt. Matching successful/active exports are reused; changed
edits get a new version automatically. No user-entered IDs or versions.

The additive local JSON upgrade creates `projects`, maps older `footage` assets
to `video`, probes their duration/audio metadata and creates missing thumbnails.
Older jobs and originals are retained; Home exposes older preview downloads.
No SQL schema or deployed Streamlit entrypoint changed.

Upload batches report per-file progress and continue after a failed file. Successful
items save to the draft immediately. Twenty-one photos can be uploaded together;
the project cap is 40 photos/clips. Unsupported or corrupt files are listed by
name so only those files need retrying. HDR conversion can take longer than a
photo upload. The FFmpeg build must include zscale and tonemap filters.

Uploads are capped at 100 MB each; photos at 40 megapixels, video at 15 minutes,
music at one hour and a project at 40 media items. This is a local pilot, not a
replacement for hosted durable storage or multi-user authorization.

## Timeline and future host integration

`editor.timeline.compile_timeline(draft, assets)` fills template slots into
schema-version-1 JSON with image/video/text/audio tracks, source in/out points,
start/duration, transitions, effects and style. `/api/timeline` returns the same
normalization for browser preview; export revalidates the draft and saves a
snapshot. `/api/projects` saves editable drafts. `/api/exports` enforces consent,
queues immutable versions and publishes verified output checksums.

`editor.timeline_render.render_timeline(timeline, store, scratch, quality)`
accepts a store whose `path(key)` resolves authorized local input files. A future
SuperAgentK worker should materialize private host assets to scoped scratch
files before calling this function and publish the returned video/thumbnail.
The earlier `editor.module` adapter remains available for legacy plan renders.
SuperAgentK login, managed Drive connections, SDK routes and packaging still
need its mini-app example/integration docs. No import-ready manifest is claimed.

## Validation and remaining phases

The tests cover mode/media restrictions, exact overlap timing, source bounds,
nonfinite numbers, template-swap preservation, export consent/versioning, mixed
image/video full-HD export with crossfade and ducked music, and a photo zoom/
slide render. Local browser QA covers mode/gallery/style/text/preview/export.

Phase 2 adds automatic captions, voice, beat detection and silence cleanup.
Phase 3 adds advanced timeline edits, the other modes and brand
kits. Phase 4 adds administration, collaboration and publishing integrations.
The original PRD reference-footage acceptance and automated quality approval
remain pending. Exports are available for human review, not labelled approved
masters. Keep the branch unmerged while main is connected to Streamlit.

## Rendered examples inside template cards

An operator can install MP4/JPG pairs rendered from approved local media:

```powershell
python -m editor.local --template-previews C:/path/to/rendered-examples
```

Use each recipe ID as the basename (for example `class-recap.mp4` and
`class-recap.jpg`). A folder can contain a subset of recipe IDs. Registration adds
or replaces those pairs in the private local data folder. Examples play inline, muted
and looping while visible, with native playback controls. Event recap can reuse the
installed `class-recap` example. For starters without samples, the gallery displays
“Preview coming soon”. In the Advanced editor, Try on my media opens the editable
live preview. Keep the source media and rendered previews private.

## Typography, themes and logos

Style now has Themes, Typography and Logo sections. Themes have labelled samples
and optional custom panel/text/accent colours. Typography offers rounded labels,
clean shadowed text, outlined text and lower thirds, regular/bold weight, a
70-150% size slider and optional shadow for clean/outlined text. Recipe JSON
contains a coordinated starting look for new edits. Explicit styling is retained
when switching templates. All controls are saved in the draft and validated in
the render timeline.

Logo uploads receive a separate transparent PNG automatically. Cleanup flood-
fills a uniform matte connected to the outside edge; it preserves enclosed white
marks, existing transparency and the original uploaded file. It is conservative
for multicolour/photo backgrounds: when no clear solid outer background is found,
the original is retained. The checkbox restores the original background. Size,
opacity and four-corner placement are adjustable, and text moves clear of the logo.
Existing local logos are prepared on startup. No image-generation service or
paid API is called by this automatic processing.

## Reusable client kits and interview mode

Style > Themes now saves named client kits (company, site, CTA, fonts, colours
and logo) for every template. The supplied interview-reel skill also informs a
question-led Interview mode for two or more source interviews. See
`docs/interview-reel-guide.md` for transcript review, manual caption row syntax,
name/role consistency, render processing and the pending ASR verification gates.
AITraining2U is an optional styling sample; it supplies no default business facts.
The six display names are Cinematic, Event recap, Photo dump beat, Launch promo,
Story slideshow and Interview reel; recipe IDs remain compatible with old drafts.

## Editable transcription

Install `python -m pip install -r editor/transcription-requirements.txt` on the
local server. In any project's Transcription tab, choose Malay, English or
Chinese (Mandarin) and the source speech range. Transcription runs locally using
faster-whisper's multilingual small model on CPU with word timestamps. The first
model download needs internet; audio is not sent to a transcription service.
The host can set `EDITOR_WHISPER_MODEL` to a provisioned multilingual model path.
The downloaded model is cached outside the repository. CPU transcription takes
longer for long recordings. Queue and model-loading/transcribing status stay visible.

Use this transcript and captions explicitly applies a result; it never silently
replaces manual edits. Edit any row's words or start/end times. You can add/delete
rows, start manually, and Undo an application or correction. Enable Show these
captions to include reviewed captions on regular template videos. Interview mode
also offers transcription per answer; its timing is relative to speech start.
Changing source/range requires a new transcription or a deliberate switch to
manual input. Word/timing edits reset review and exports require review again.
Chinese results select the installed Chinese font when available; hosts must
provide a suitable CJK font (for example Noto Sans CJK on Linux). Recognition
accuracy varies with speech, dialect, background noise and mixed languages;
Chinese selection means Mandarin recognition, not translation or Cantonese support.
No final-render speech-verification gate is claimed.

## Content queue

The local queue runs with Mock by default. See [Queue and publishing](../docs/publishing.md)
for approval, scheduling, and optional Google Sheet or webhook configuration.

### Campaigns and weekly autopilot

Start with **Campaigns** and select a Brand Profile. Enter one brief and choose
platforms. For example, use `Raya promo, 20% off all courses, 1–14 March 2027,
3 posts a week`. The Director suggests a template, approved inputs and dated
items. **Suggest dates and inputs** fills the optional overrides. If the brief
omits a date or year, provide it explicitly. A promotion needs a specific offer
date and a claim instruction, which can come from the Brand Profile's default
CTA. Review each planned publishing time, input and photo, uncheck any item to
remove it from the batch, and select **Generate all accepted items**.

The existing approval setting applies to each rendered item. Review is the
default and leaves drafts in **Queue**, where **Approve planned times** uses the
reviewed plan. Auto schedules the planned times while they are still in the
future. Each group of platforms sharing a time uses one queue record and all
groups share the same render.

Weekly autopilot starts off. Configure a rate, templates, reviewed inputs,
photo permission and platforms, then choose **Dry-run next week** to inspect
next week's dates and photo assignments. A dry run makes no model calls, renders
no videos and adds no queue records. Enable the rule explicitly to run on
Mondays in Asia/Kuala_Lumpur. Keep the server running on Monday to generate the
following Monday–Sunday batch. It can catch up later that Monday after a
restart. Dates and offers belong in manually reviewed campaigns. Weekly plans
skip photos used or reserved within 30 days for the same Brand Profile and
surface missing facts or too few photos in **Campaigns → Notifications**.

Optional per-profile keys in the JSON file selected by
`EDITOR_PUBLISHER_CONFIG` use the existing Brand Profile ID:

```json
{
  "your-brand-profile-id": {
    "publisher": "mock",
    "best_times": {"IG": "09:00", "FB": "18:30"},
    "campaign_posts_per_week": 3,
    "generation_concurrency": 1,
    "generation_cap_usd": "0"
  }
}
```

Hours are read in Asia/Kuala_Lumpur. Platforms without an entry use 12:00 MYT.
The sheet publisher requires a shared time for all its configured platforms.
The concurrency limit covers in-flight content per Brand Profile, while the
existing FFmpeg executor renders serially. Campaigns default to one active item
per profile and manual generation retains the previous queue capacity when
there is no configured override. The optional USD cap overrides
`AUTOPILOT_WORKSPACE_CAP_USD` for that profile. Paid planning and generation
still require the existing per-call estimates. Caps use the existing ledger
and Mock remains free.

Startup migration `campaign_version=1` adds campaign plans, weekly rules and
run IDs, notifications, and photo-use history to the local state. Existing
drafts, approvals and schedules are preserved. Interrupted items use the
existing failed-on-restart status. Waiting campaign items remain eligible and
the same campaign or weekly run cannot create duplicate posts on restart.

## Before and after transformation reel

This starter template automatically uses the server-side [before-after-reel skill](../skills/before-after-reel/SKILL.md), not the generic slideshow renderer. Install `editor/reel-requirements.txt`. Inter is bundled under its SIL Open Font License; explicit brand fonts and installed CJK fonts remain supported.

Upload two aligned views of the same subject, Before first and After second. Matching aspect ratios are required; different source resolutions are rescaled without changing proportions. Describe the change in at most eight words (24 Chinese characters). The edit is fixed at 469 frames / 15.63 seconds: before, light-sweep reveal, after, comparison slider, optional side-by-side when it fits, and end card. Shorter revisions are rejected rather than silently dropping the beat structure. Supported sizes are 9:16, 4:5, 1:1 and 16:9.

Client footage uses solid background padding and the full image as the subject box. It never extends pixels over people. Generic hooks and the supplied change/CTA are used; feature-point callouts are omitted because no client-confirmed coordinates are available. The example's product claims and callout locations are never reused for another business. The original procedural score is generated locally, synchronised at 96 BPM and normalised to -14 LUFS / -1.5 dBTP. No paid service or voiceover is involved.

The supplied Kopi Ria example may use its reviewed subject box and plain-background extension. Render its contact sheet first, then its 16:9 sample with the skill CLI. Keep client examples outside Git and install the sample MP4/JPG pair with `--template-previews`. Generated timeline payloads add a versioned `before_after_reel` field; existing saved content and media are untouched and require no state migration.

## Countdown date reel

Every new Countdown plan uses the supplied [countdown-reel skill](../skills/countdown-reel/SKILL.md). It renders a fixed 15 seconds / 450 frames at 30 fps: hook, arch reveal, announcement, rolling calendar day, month/year, next action and arch end card. It counts up to the event's day of the month; it never claims a number of days remaining. Revisions retain the fixed beat structure; shortening is rejected with an explanation. Old shortened slideshow plans adopt the full skill edit when regenerated.

Upload one to four photos in order: calm wide view, inviting scene, people/experience, hero. The four slots map to [1,1,1,1], [1,1,2,2], [1,2,3,3] or [1,2,3,4]. The client's occasion, date, business name and existing CTA are the only facts used. No offer, place, promotion or booking claim is copied from the Pilates sample. The selected date includes its year; month labels support English, Malay and Chinese. Keep the occasion to 12 words / 36 Chinese characters.

The original Cormorant fonts and OFL license are bundled. With Pillow/RAQM, the renderer requests lining numerals; without RAQM, fontTools applies the same font's lining-figure substitutions to an in-memory font. This avoids the old-style digit 1 without installing a system DLL. Install editor/requirements.txt, which includes editor/reel-requirements.txt. Chinese uses an installed CJK font or the client's configured font.

For arbitrary client photos, the adapter fits the entire photo in a protected picture area rather than guessing face coordinates or cropping people. Portrait titles and end-card copy remain clear of photos and the 9:16 UI safe areas. During the portrait counter, the photo is replaced by a solid background so numerals never cover a face. The provided, human-reviewed sample retains its full-bleed framing and focus/subject_top coordinates. The skill's original 100 BPM soundtrack is generated locally and normalised through the existing export finisher. No paid calls or new keys are required.

The private Pilates MP4/JPG pair is installed with --template-previews. Client/example media are not committed. New timelines carry a version-1 countdown_reel field; existing saved jobs retain their old renderer and need no migration. Saved projects and uploads are preserved.

## Event Recap mix-and-match reel

The Event recap starter uses the supplied [recap-reel skill](../skills/recap-reel/SKILL.md) for every new generation/revision. It keeps the existing 30-second duration, with 120 BPM cuts, a title, photo/video montages, short supplied highlights, optional quote/statistics cards and a branded end card. Shorter revisions get an explicit explanation; older shortened plans adopt the full beat edit when regenerated.

Upload 2–10 photos or MP4/MOV clips in story order. The first item introduces the event; remaining media form duos/trios or a single-media scene. Clips are muted under the original local score, slowed by at most 1.6x and then held if needed. The existing ingest service prepares SDR working media and thumbnails for video planning. Use clean source footage: burned-in captions/graphics are not removed automatically. Brand-library and campaign auto-selection remain photo-only. The machine Agent API currently uploads/selects photos; mixed clip upload is available through the local app.

Use the Event name (up to 96 characters), Highlights and Audience fields. Short complete highlight clauses become list items; longer details remain available in the social caption. An explicit `Participant said: “exact words”` creates a quote card without a speaker image, so it cannot imply the wrong person said it. Only an explicitly supplied count paired with participants/people/customers (or equivalent Malay/Chinese labels) creates a statistic. A year or a product number does not become an attendance count. Without a quote or count, those scenes are omitted. No AITraining2U claims, accreditation, website, quotes or numbers are reused for another brand.

The native layout is 1920×1080 landscape and is the default choice. Other existing output ratios fit the complete widescreen layout on the brand background, preserving text and faces; these are not native portrait compositions. The adapter contains whole client photos/clips within panels and reserves a separate caption band, so it neither cover-crops nor blurs faces. Human-reviewed reference media retain the supplied focus crops. The registered transparent logo and exact supplied website are used on title/end cards. English/Malay/Chinese labels and installed CJK/client fonts are supported. The original 120 BPM score is generated locally and normalised by the existing export finisher.

There are no new dependencies beyond editor/requirements.txt and its reel requirements, and no new keys or environment variables. The supplied sample MP4/JPG is installed privately as `event-recap` with --template-previews, replacing the old class-recap fallback. Reference/client media stay out of Git. New timelines add version-1 recap_reel; old jobs stay readable without a root-state migration.

## Promo Offer ticket reel

Every new Promo offer generation/revision uses the supplied [promo-reel skill](../skills/promo-reel/SKILL.md): fixed 15.5 seconds / 465 frames at 30 fps, with a ticket reveal, amount animation when supplied, date chip, numbered claim steps and original 120 BPM soundtrack. Old 15-second plans adopt the new edit on regeneration; shorter revisions are rejected with an explanation.

Choose 1–4 photos in story order (hero, offer, detail, claiming experience). Slots follow [1,1,1,1], [1,2,1,2], [1,2,3,3] or [1,2,3,4]. The native composition is 1920×1080 landscape, now the default. Other ratios fit the entire widescreen composition on the brand background rather than claiming native portrait layouts. Client photos are contained without cropping, and the ticket, text and CTA stay outside the photo column. Any existing registered brand logo is placed in the top-left reserved area. Reference photos retain their reviewed focus crops.

The complete offer and conditions are preserved in the ticket text (up to 180 characters, or 80 Chinese characters); the renderer fits all condition lines rather than truncating to two. Only one unambiguous supplied monetary/percentage token is animated, retaining qualifiers such as “Up to”. Multiple amounts, product numbers and negated amounts use a neutral Offer label instead of guessing. Explicit standalone FREE/Percuma can appear; no free offer is invented. Claim instructions accept 1–3 semicolon-separated steps (72 characters per step / 144 total, or 32/72 for Chinese). Literal codes such as *123# are preserved as data, not treated as emphasis instructions. No phone, website, amount, limitation or eligibility rule is borrowed from the example.

The current app date picker provides one featured date, so new renders show one calendar-computed weekday chip with the correct day/month/year. Explain date meaning (start, expiry or event date) in the offer text; the renderer does not invent a deadline. The supplied Show Unit reference has its own explicitly supplied two-day range and retains two chips. English, Malay and Chinese date labels are supported, along with the configured CJK/client font.

The script uses the supplied OFL Cormorant fonts, bundled OFL Inter and the existing fontTools lining-figure fallback on Windows without RAQM. The existing reel dependencies suffice; no new package, API key or environment variable is needed. A new version-1 promo_reel field is added only to new timelines; old jobs remain readable without a state migration. Keep reference media private and install the promo-offer MP4/JPG pair with --template-previews.


### Showcase Tour carousel

The starter Showcase Tour uses `skills/showcase-reel/SKILL.md` via `editor.showcase_reel`: 3–12 ordered photos, title/numbered steps/closing card, sliding carousel and original 96 BPM score. Duration is 5 seconds per photo, or 4 for 10–12 (15–45 or 40–48 seconds); shorter revisions use 4 seconds per photo. Existing saved plans adopt valid carousel pacing when regenerated; language revisions preserve it. Review that each approved headline matches its actual photo. Mock captions are deliberately generic where no reliable description exists.

Fill Brand profile's actual default CTA and website/WhatsApp/phone to add a closing button/contact. Empty fields are omitted and no sample facts are substituted. Complete client photos fit inside cards, preserving faces; the standalone example may use reviewed subject-specific pans. Native 16:9 is the default, and other ratios fit the full composition. Fonts and colours use the existing brand settings, with bundled font fallbacks and existing CJK discovery. No extra key/package or state migration. Timeline configuration is additive `showcase_reel.version = 1`.

For the local gallery, install the approved sample as `showcase-tour.mp4` and a matching `showcase-tour.jpg` in the private `--template-previews` folder. Sample video, photos, sample configs and generated outputs remain outside Git.


### Testimonial Quotes reel

`skills/testimonial-reel/SKILL.md` is used through `editor.testimonial_reel` for every new generation/revision. Enter quote 1 and optionally quotes 2–3, each followed by an optional name/role field (60 characters). Original words, punctuation and language are kept; empty quotes are omitted. Limits are 30 words / 300 characters, including at most 90 Chinese characters per quote, and 90 seconds overall. Obtain a shorter genuine quote from its author if needed. Language changes affect titles only; the engine never translates/shortens quotations.

Choose no more photos than completed quotes: one per quote, or fewer to repeat in order. Nonempty quotes pair cyclically with the selected photos. The required permission checkbox confirms rights and that any portrait shows the actual author; otherwise use products/places/general context. The Agent API's `permission: true` has the same meaning for testimonial jobs. Review each pairing before approving.

The intro, alternating split-screen word reveals, attribution/counter and branded end card use the supplied calm 96 BPM score. Reading time follows quote length; beat boundaries are rounded to 30 fps frames. Full images are contained to avoid face crops; no sample focus coordinates. Native 16:9 is default; other ratios fit the complete landscape video. Add actual default CTA/contact and optional first claim in Brand profile for the end card. Missing fields stay absent. Real prepared transparent logos are composited only on that end card.

No extra dependency/key or stored-state migration. Additive `testimonial_reel.version = 1` timeline data. Only this recipe supports six fields, to accommodate three genuine quotes and optional attribution. Font fallbacks are bundled and Chinese fonts use existing discovery. Install the private approved reference as `testimonial-quote.mp4` + `testimonial-quote.jpg` in `--template-previews`; reference media/configs/outputs are never committed.


### Three Tips reel

`skills/tips-reel/SKILL.md` runs through `editor.tips_reel`: 25 seconds, hook/three tips/sign-off, dealt photo cards, word pops, scribbled emphasis, handwritten notes, progress dots, three beat slams and the original funky 120 BPM score. Select 1–4 photos in order; mapping is 1→[1,1,1,1], 2→[1,2,1,2], 3→[1,2,3,1], 4→[1,2,3,4]. Full photos are contained, preserving people. Arrows are omitted unless correspondence can be verified in a future flow. Native 16:9 defaults; other ratios contain the whole edit.

Enter a specific topic within 72 characters/12 words (24 Chinese characters). Optional exact tip headlines support 60 characters/6 words (20 Chinese characters). The existing text provider drafts tip copy server-side and logs its usage separately from the Director/caption calls. Mock/fallback copy uses generic goal/practice/review actions and generic notes, with exact supplied tips overriding headlines; the UI discloses this. Review practical accuracy and photo relevance before approving. A configured text provider supplies topic-specific drafts; no vendor key is exposed to the browser. All formats and caption rewrites reuse the same saved timeline copy.

The fixed edit cannot be shortened through revisions. Existing saved plans adopt 750 frames on regeneration. Actual profile CTA/contact/prepared transparent logo appear at sign-off; empty fields are omitted. Chinese text uses an available Chinese font instead of unsupported handwriting glyphs; Latin notes retain Caveat. Additive `tips_reel.version = 1` config, no state migration or extra package/key. Recipe validation now allows four fields only for this starter. Keep private samples/configs/outputs outside Git. Install `tips-explainer.mp4` + `tips-explainer.jpg` in the existing private `--template-previews` folder.


### Shared Back navigation

Every screen has a shared Back control above its content. It follows in-app page history, retains the creation draft and restores the correct result ID. Home is the starting page, so its Back control is disabled; a reload starts fresh navigation history. Upload batches retain the existing navigation guard, and template auditions restore their previous editor state when leaving. Duplicate page-specific back controls have been removed. Run `node editor/tests/test_navigation.js` for the navigation regression checks. No state migration, package or server restart is required.
