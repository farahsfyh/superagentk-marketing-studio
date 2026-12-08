# Source-first template engine

The local picker now exposes seven supplied templates, in the supplied order. The HTML scene art, fonts and score engine are under `studio_engine/`. Each folder retains its server-only SKILL.md and global-chip defaults. Prompts never enter the browser.

## Run locally

Install `editor/requirements.txt`, `editor/source-requirements.txt` and `editor/transcription-requirements.txt` into the app's Python environment, then run `python -m playwright install chromium`. Start the existing loopback server with FFmpeg/FFprobe on PATH or explicit flags. To install the supplied sample videos privately, pass `--source-samples "C:/path/to/Brand Video Studio templates"` once. Sample media are copied into the private data root, never into Git.

## Source and jobs

`/api/source-content` accepts a template ID, workspace/profile ID, source text or a public URL, registered asset keys, permission and validated chips. PDF, DOCX, XLSX, CSV, text, images, videos and music are uploaded through the existing asset route. The server reads the SKILL, extracts source facts, calls the configured text adapter with the usage ledger, validates numeric claims and citations, preprocesses registered real media, and invokes `studio_engine/engine/rec.py` on the existing background executor. Frame progress is persisted and polled by the existing UI.

Results use the existing content/job records and approval/queue routes. The result exposes captions, MP4 download and editable content JSON. Re-render makes a new item and preserves the supplied JSON and original profile snapshot. Source frame paths, word timing and face data cannot be replaced by edited JSON. Every project keeps its job JSON, source evidence, media preparation and private render diagnostics under `local/source-projects/<id>/`.

## Privacy and source grounding

Only public HTTP(S) sources are fetched. DNS results are checked, validated addresses are pinned, redirects are rechecked and reads are bounded. File URLs/private services are rejected. Screen auto-blur conservatively masks all OCR text, including names; OCR failure protects the full frame. Turning it off is an explicit chip choice. Source media and model prompts are not public static files.

Mock uses literal source facts and generic connective copy. It does not translate text; the result identifies a pending second-language translation. A configured text adapter supplies translated bilingual labels. Mock voiceover remains a timing cue; the Windows speech adapter can synthesize installed language voices. Speech recognition uses the existing local Whisper adapter and real word timestamps.

## Migration and compatibility

The additive `source_template_version=1` migration records suggested replacements without changing old project objects, content objects, outputs, assets or profile snapshots. Countdown maps to the upcoming-event ending of Recap; Event recap to Recap; Showcase to Screen; Testimonial to Talking-head; Three tips to Quiz or Document. Legacy videos open read-only, with buttons to start a new mapped video. New campaigns and weekly rules select from the seven source templates and store their source text, registered files and validated chips. Campaign dispatch uses the source renderer and existing approval/delivery rules. Weekly visual sources are rotated without reusing recent photos or recordings; text, documents and music can be reused. Saved legacy campaigns/rules and agent contracts retain their original renderers. The new picker never mixes in retired recipes. No hosted deployment is part of this local change.

## Acceptance artifacts

`python -m editor.source_qa <prepared-private-samples> <private-output> --matrix --videos` reproduces reference renders and exports scene start/middle/end stills for all four ratios and five styles. Layout diagnostics inspect actual text ranges and ignore the intentional camera movement of scene transitions. The approved native size/style bypasses alternate-layout adjustments. Every adaptation is inspectable in the stills and JSON report. Keep these media artifacts private.


## Workspace pages

Home, Queue, Settings, Brand profile and Campaigns use the source-first vocabulary. Queue shows template/ratio/length and live render progress. Settings explains source requirements, brand snapshots, speech and privacy. Brand photos can be selected directly in Create content or a campaign, and optional contacts/photos no longer block profile completeness. The template Style controls approved fonts; the legacy font picker appears only when Advanced edit is enabled.
