# Brand Video Studio

A local marketing app: save a business profile once, choose a template and photos,
then generate a video and social captions. Review it, request a change, or approve
it for a scheduled publishing workflow. The old manual editor and editable
Malay, English and Mandarin transcription remain available under Advanced edit.

The seven source-first templates and their setup are described in [the source template guide](docs/source-templates.md). Existing videos retain their original brand snapshots and open without migration of their media.

A separate **Start from scratch** card adds prompt approval and reusable custom layouts; see [custom templates](docs/custom-templates.md).

## Run the local app

Use Python 3.10+ with FFmpeg and FFprobe installed:

```powershell
python -m pip install -r editor/requirements.txt
python -m playwright install chromium
python -m editor.local
```

Open **http://127.0.0.1:8765/**. If media tools are not on PATH:

```powershell
python -m editor.local --ffmpeg C:/tools/ffmpeg.exe --ffprobe C:/tools/ffprobe.exe
```

For local speech recognition, also install:

```powershell
python -m pip install -r editor/transcription-requirements.txt
```

The speech model downloads on first use. Choose an installed CJK font for Chinese
output; Windows Chinese sans is detected, and Linux operators can install Noto
Sans CJK. The full setup guide is [editor/LOCAL_DEMO.md](editor/LOCAL_DEMO.md).
The Streamlit entrypoint now hosts an isolated review of the same studio interface.
Each browser session starts with a fresh Demo brand; uploads and projects are temporary.
Text generation and publishing use Mock, so reviewing cannot post to real accounts.
Uploads in the review are limited to 20 MB per file. Template sample videos come from
the checksum-verified GitHub release listed in `demo-previews.json`.

Community Cloud: branch `main`, entrypoint
`SuperAgentK Streamlit GitHub files/streamlit_app.py`; no secrets are required.
The root requirements and system packages install the renderer dependencies.

The **Before and after** starter uses the bundled transformation-reel skill for
a fixed 15.6-second reveal, comparison slider and original beat-matched music.
Upload matching views in Before/After order and give a short description of the
change.

The **Countdown** starter uses the supplied arch-reveal skill with a rolling
calendar day, month/year and an original 100 BPM score. Give the occasion, date
and one to four photos in story order.

The **Event recap** starter mixes photos and muted clips using the supplied recap
skill, with 120 BPM montages and fact-grounded optional quote/statistics cards.
Its native layout is 16:9; other ratios fit the full widescreen composition.

The **Promo offer** starter uses the supplied ticket-reveal skill with exact
offer terms, date chips and numbered claim steps. Its native layout is 16:9.

The skills render locally and support all four formats, including 4:5. See the
[template notes](editor/LOCAL_DEMO.md).

## Create and schedule content

1. Fill in **Brand profile** with the business facts, languages, style and photo
   library. The AITraining2U profile is an optional example, not another client's
   default. Review approval is the default.
2. Pick one of seven templates, enter any required facts, and choose photos or
   let the app select from the library.
3. Choose formats and **Generate**. The app writes a story, renders the original
   photos with text and licensed music, and prepares long and short post copy.
4. Use **Regenerate**, **Change it**, or **Approve**. The Queue displays schedules,
   submission state and individual platform results.
5. In **Campaigns**, turn one brief into a dated plan, remove unwanted items,
   and generate the accepted items. Weekly autopilot is off until enabled;
   dry runs make previews without queuing posts.

Mock text/vision and publishing are the defaults. They run without paid API keys
or real social posting. Mock publishing writes local outbox receipts. Speech
transcription uses a locally cached model; optional Windows narration requires a
matching installed voice and is disabled in the shipped templates.

## Operator integrations

- [SuperAgentK Agent API setup](docs/agent-api.md)
- [Agent OpenAPI 3.1 contract](docs/openapi-agent.json)
- [Director and model configuration](docs/render-plan.md)
- [Private Google Drive/Sheet and n8n publishing](docs/publishing.md)
- [Renderer contracts and local API](docs/render-plan.md)
- [Interview workflow and client branding](docs/interview-reel-guide.md)

The machine API uses a dedicated loopback listener (`--agent-only`), isolated
workspace data and keys provisioned to private files. Keep the password-free
operator editor off public ingress. See the Agent API guide for the authenticated
routes, key provisioning and the TLS gateway boundary.

Real generation providers need operator credentials and cost settings; live
publishing needs the configured Drive/Sheet or n8n destination and its
permissions. Keep secrets in environment variables or a private settings file
outside the repository. Generated content needs the workspace's review/auto
approval rule, including when requested by an agent.

## Data and testing

Local metadata, media and outputs live under `.editor-local/`, or the folder
chosen with `--data`. Back up the entire data folder. Startup migrations preserve
existing projects and records. Run only one app process for a data directory and
keep it running for scheduled work. This is a loopback pilot; deploying the
multi-client API requires the host's authenticated access and private storage.

Run the active editor tests with its dependencies and FFmpeg available. Retired
Streamlit UI fixtures are excluded from the local app's acceptance checks:

```powershell
python -c "import pathlib,unittest; l=unittest.TestLoader(); s=unittest.TestSuite(l.discover('editor/tests',pattern=p.name) for p in pathlib.Path('editor/tests').glob('test_*.py') if p.name != 'test_ui.py'); r=unittest.TextTestRunner(verbosity=2).run(s); raise SystemExit(not r.wasSuccessful())"
```

Some media/optional voice checks skip when their tools are unavailable. Real
provider and social-account acceptance checks require configured credentials;
a successful Mock receipt is not a confirmed real social post.

Showcase Tour now uses the supplied carousel skill: 3–12 ordered photos, numbered steps, real brand CTA/contact and an original 96 BPM score. See `editor/LOCAL_DEMO.md`.

Testimonial Quotes uses the supplied reel skill: verbatim quotes, optional attribution, paired photos, reading-time pacing and a branded end card with the original 96 BPM score. See `editor/LOCAL_DEMO.md`.

Three Tips uses the supplied 25-second reel skill with dealt photo cards, handwritten notes and original 120 BPM music. Optional exact tips and server-side AI drafting share copy across videos and captions; Mock remains free. See `editor/LOCAL_DEMO.md`.
