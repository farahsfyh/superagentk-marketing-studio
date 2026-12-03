# Local Video Editor

This demo runs independently of Streamlit. No Google connection, client ID,
client secret, password or paid generation API is needed. Original footage,
saved plans, render statuses and previews stay in `.editor-local/` on this
computer. This is a single-user development tool, bound to 127.0.0.1; do not
expose it publicly or use it as a hosted multi-user service.

From the repository root:

```powershell
python -m pip install Pillow
python -m editor.local
```

Install FFmpeg and FFprobe on PATH, or supply their executable paths:

```powershell
python -m editor.local --ffmpeg C:/tools/ffmpeg.exe --ffprobe C:/tools/ffprobe.exe
```

Open http://127.0.0.1:8765. Upload footage (MP4/MOV), your actual PNG logo and a
licensed TTF/OTF font. Add scenes with in/out times, captions and verified people
details. Confirm cut boundaries and font permission, then render. Jobs show
queued, rendering, failed or ready for review. Successful previews play in the
browser and download as one combined MP4 with opening and closing cards.
The server processes one render at a time. An interrupted render becomes failed
after restart; the browser selects the next version when you retry. Saved versions are immutable.
Uploads are limited to 100 MB each. Back up the data folder yourself.

The preview uses fit framing and manual captions. It does not yet automate
transcription, scene selection or face tracking. The existing renderer reports
pending quality checks; previews are not approved PRD master exports. No actual
reference footage/reel acceptance test has been supplied yet.

## SuperAgentK integration boundary

`editor.module.render_preview(plan, format_name, store, scratch, job_id)` is the
framework-independent entrypoint. It accepts the validated versioned plan from
`editor.plan`, a requested format, a temporary directory, an alphanumeric job ID
and an injected storage object implementing:

- `download(object_key, destination_path)`
- `upload(object_key, source_path, mime_type)`

It returns JSON-safe video/thumbnail object keys, dimensions, duration, checksum,
technical checks and pending human-review checks. All inputs must share the
plan's workspace prefix. The host must enforce authenticated workspace access,
persist jobs and versions, run this function in a background worker, and provide
authorized media downloads. The local HTTP server is only a demo host.

For SuperAgentK, reuse its existing sign-in and managed Drive connection. The
operator configures any OAuth application once on the server; end users should
only see a connection button. Exact SuperAgentK routes, SDK hooks, storage
adapter and packaging remain pending its mini-app example or integration docs.
This repository does not claim to provide an import-ready SuperAgentK manifest.

Keep this change on its feature branch until the intended host is ready.
Merging to main may trigger the existing Streamlit deployment.
