# AGENTS.md — Brand Video Studio

Instructions for coding agents (Codex, Claude Code) working in this repo. Read this file before every task.

## What this app is (and is not)

SuperAgentK's marketing mini app. An SME gives its business context and photos **once**, picks a template, and the agent writes, renders, captions and posts the content to its social media.

- **We sell automation and agents. We are not building Canva or CapCut.**
- The user never edits a timeline and never writes a prompt. Prompts are hidden inside templates.
- Reference output: https://www.aitraining2u.com/selangor — a 70-second Malay tour of eight demos, photos + short on-screen text + music, no voiceover. Made from prompt + context + pictures.

## Source-first template picker

- The local starter catalog is now `editor.source_templates`; its seven recipes, HTML renderer, fonts and server-only skills live under `studio_engine/`. See `docs/source-templates.md`.
- `editor.source_content.SourceContent` runs these jobs on the existing executor. Legacy renderers below remain for saved projects and existing campaign/API contracts. Do not mix their retired starters into the new picker.
- Run the reference and layout gates with `editor.source_qa`; keep sample media and exported artifacts private under `.editor-local/`.

## Custom compositions

- `editor.custom_studio` adds approval-first one-off compositions and My templates. `editor.custom_render` applies the job-only asset server, browser request allowlist and CSP. See `docs/custom-templates.md`.
- Keep this mode additive: it may write its own job HTML/JSON, but must never modify `studio_engine/engine` or the seven built-in HTML files.

## Current stack

- The local app runs on Python 3.10 and uses the standard-library HTTP server, vanilla JavaScript and CSS, Pillow, FFmpeg and FFprobe.
- Template exports consume a compiled timeline. The older preview pipeline consumes a versioned segment plan. See [the renderer contracts](docs/render-plan.md) before integrating generation.
- The current editor works with supplied original media. Keep local development on loopback and keep private state and media out of Git.

## Rules that must never be broken

1. **No API keys in code, prompts, logs, commits or test fixtures.** Keys come only from environment variables or an encrypted settings file outside the repo. Never print a full key; show at most the last 4 characters.
2. **Template prompts never reach the browser.** `/api/catalog` must strip every `prompt` block. Only the server reads them.
3. **Never invent business facts.** Business name, offer, price, date, address, phone, website and claims come only from the brand profile or the user's inputs. If a template needs a fact that is missing, ask for it in the form — never let the model fill it in.
4. **Every model goes through an adapter** (`providers/llm/`, `providers/vision/`, `providers/tts/`, `publishers/`). No route or page calls a vendor's HTTP API directly.
5. **Mock must keep working.** Every feature must run end to end with Mock text model + Mock publisher, offline, without spending credits.
6. **Nothing is posted without an approval rule.** Each workspace has `approval: "review" | "auto"`. Default is `review`. Auto-posting is only allowed when the workspace owner switched it on.
7. **Every billable call writes one row to the usage ledger** (workspace, provider, model, tokens or seconds, estimated cost, time). Caps read only from the ledger.
8. **Logos are overlaid by the renderer**, never drawn by a generative model.
9. **Never cut off speech, never cover faces with text**, keep text inside 9:16 safe zones (top 220 px and bottom 380 px reserved on 1080x1920).
10. **Data migrations are explicit.** Changing the shape of `local/` state needs a migration function and a note in the PR.
11. **Small PRs.** One prompt = one branch = one PR. Don't refactor unrelated code. Keep the existing manual editor code working but out of the main flow.

## Before you say a task is done

- `python <server entry>` starts the app on 127.0.0.1:8765 and every screen loads with no console errors.
- With Mock providers, one template goes from photos → generated plan → rendered MP4 → captions → queued post, end to end.
- New logic has tests (plan validation, prompt filling, caption length limits, scheduler, publisher adapters).
- The PR description lists what changed, how you tested it, and anything the owner must do (new env var, new package, migration).

## Architecture notes

- Start from the repo root with `python -m editor.local` at `http://127.0.0.1:8765`. `editor/local.py:main` binds a `ThreadingHTTPServer` to loopback. FFmpeg and FFprobe can be on PATH or supplied with `--ffmpeg` and `--ffprobe`. See [local setup](editor/LOCAL_DEMO.md) for dependencies. Use local Python checks for this flow.
- `editor/local_ui/index.html`, `app.js`, `brand-profile.js` and `style.css` are served directly by `editor.local.handler`. The [local API map](docs/render-plan.md#local-api) lists every route.
- `editor.local.Demo` keeps projects, assets, brand kits, jobs, transcription tasks and optional template preview entries in `.editor-local/state.json` by default. `--data` changes the root. Asset keys are relative to that root, such as `local/assets/…`, `local/outputs/…` and `local/template-previews/…`. Keep the data root private.
- Read profile facts through `Demo.brand_context(workspace_id)`. The workspace ID is the brand kit ID in this local app. `editor.brand_profiles.migrate_brand_profiles()` backfills old kits at startup.
- `editor.template_recipes.load_recipes()` validates schema-version-2 JSON files under `templates/`, and `fill_prompt` expands server-only placeholders from supplied facts. `editor.timeline.recipes()` selects the six Advanced editor layouts. The starter and Advanced catalog routes remove both prompt fields and add preview URLs for installed local example media.
- `Demo.export()` compiles the draft with `editor.timeline.compile_timeline()`. `Demo.run()` calls `editor.timeline_render.render_timeline()` for template exports. Legacy preview jobs use `editor.module.render_preview()` and `editor.render.render()`, with validation by `editor.plan.validate()`.
- One in-process render executor thread handles queued jobs and launches FFmpeg/FFprobe subprocesses. Transcription runs in a separate single-thread executor. Job records persist, and interrupted jobs are marked failed on startup. The hosted PostgreSQL and Drive workers are separate from this local flow.
- Run `python -m unittest discover -s editor/tests` with the editor dependencies and media tools available. Task 0 maps existing behavior. The full Mock-to-post gate requires the upcoming generation and posting features.

- Every new starter `before-after` generation and revision uses the server-side `skills/before-after-reel/SKILL.md` compositor via `editor.before_after_reel`. Preserve its beat edit and client-specific facts; never copy Kopi Ria example text/coordinates into client renders. See `editor/LOCAL_DEMO.md` for adaptation rules.

- Every new starter `countdown` generation and revision uses `skills/countdown-reel/SKILL.md` through `editor.countdown_reel`. Keep the selected calendar date and client photo order, the fixed 15-second edit and original 100 BPM score. Never import Pilates example copy or people coordinates into another client job.

- Every new starter `event-recap` generation/revision uses `skills/recap-reel/SKILL.md` via `editor.recap_reel`. Support mixed local photos/clips without cropping faces. Only explicit client quotes/counts create those scenes; quotes use a brand-only card unless a speaker pairing has been verified. Sample AITraining2U facts are never client defaults.

- Every new starter `promo-offer` generation/revision uses `skills/promo-reel/SKILL.md` via `editor.promo_reel`. Preserve complete offer terms and literal claim codes. Animate only an unambiguous supplied money/percentage amount, compute weekday chips from the selected date, and keep the ticket/CTA clear of client photos. Never reuse Show Unit sample facts.

- Every new starter `showcase-tour` generation/revision uses `skills/showcase-reel/SKILL.md` through `editor.showcase_reel`. Keep selected photo order, one main scene per photo, full-image fitting and only actual client CTA/contact. Never import car-detailing sample claims or crop coordinates.

- Every starter `testimonial-quote` generation/revision uses `skills/testimonial-reel/SKILL.md` via `editor.testimonial_reel`. Preserve full original quote text/language and supplied attribution independently of AI. Only explicit portrait/author pairing with permission is allowed; use context photos otherwise. Never reuse sample quotes, claims or people coordinates.

- Every new starter `tips-explainer` generation/revision uses `skills/tips-reel/SKILL.md` via `editor.tips_reel`. Keep the 25-second edit, ordered safely fitted photos and real brand facts. Exact supplied tip headlines override AI drafts. Mock uses clearly disclosed generic advice; never import chicken sample advice or subject coordinates as client defaults.

- The Streamlit Community Cloud review uses `editor.streamlit_preview` and `editor.review_host` to host the same frontend through a component RPC bridge. It creates isolated temporary sessions, only exports registered media/fonts, and forces Mock providers/publishing. Never mount the local data root or load production credentials in this review.
