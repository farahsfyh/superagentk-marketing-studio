# Google Drive pilot

The owner selected Google Drive for the initial editor. This pilot stores assets,
immutable plan snapshots, render job records, usage records, and previews in one
private Drive folder. It does not require PostgreSQL or Supabase. The previous
Postgres worker remains available as a later backend option.

Use one Streamlit instance and one render worker for the folder. The UI serializes
writes within its process; this is a small private pilot rather than a distributed
queue. The worker can run on the owner's computer. It must remain running to pick
up queued previews. The existing engine and PRD reference/quality gates still
apply.

## Connect Drive from the app

The editing workflow is now:

1. Open the studio.
2. Click **Connect Google Drive** and sign in to the account that owns the footage.
3. Allow Google's requested access, then return to the original editor tab.
4. Paste the Google Drive folder link and click **Use this folder**.

The app validates the folder and checks that the account can save files there.
Users do not copy access tokens or refresh tokens into Streamlit.
Use **Change Drive folder** in the sidebar to select another folder.

Credentials and the chosen folder stay in the current Streamlit session.
Each browser session authorizes its own Google connection. A browser reload,
server restart or redeploy can require another Google sign-in. Footage, edit plans and renders remain in Drive.
The app never writes OAuth credentials to Streamlit's local disk.

## One-time owner setup

Google requires an OAuth application before a custom app can request Drive access.

1. In Google Cloud, enable the Google Drive API and configure the consent screen.
   Create an OAuth client with type **Web application**.
2. Register the hosted app's exact callback as an **Authorized redirect URI**.
   For the current deployment it is:
   `https://superagentk-marketing-studio.streamlit.app/`.
   Use that same value in GOOGLE_OAUTH_REDIRECT_URI.
3. Add the following server-side Streamlit Secrets. Replace the example values
   with the Web application's client settings.

```toml
GOOGLE_OAUTH_CLIENT_ID = "your-web-application-client-id"
GOOGLE_OAUTH_CLIENT_SECRET = "your-web-application-client-secret"
GOOGLE_OAUTH_REDIRECT_URI = "https://superagentk-marketing-studio.streamlit.app/"
```

The workspace defaults to `farah-editor`; optionally set EDITOR_WORKSPACE_ID
to keep another existing workspace identifier. A folder ID and manually copied
GOOGLE_DRIVE_OAUTH token table are unnecessary for the new sign-in flow.
The legacy GOOGLE_DRIVE_OAUTH and GOOGLE_DRIVE_FOLDER_ID configuration still works.

OAuth uses random single-use state, PKCE, a ten-minute sign-in timeout and
server-only token exchange. The Google callback tab does not acquire the studio
session or its credentials. Only the original browser session
receives its sign-in result from the server. The app requests offline Drive access so
it can refresh short-lived access tokens during the active server session.

Official references:
[Google web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)
and [Drive authorization](https://developers.google.com/workspace/drive/api/guides/api-specific-auth).

## Authorize the worker computer

The worker still needs Drive authorization of its own. Use the **same Web OAuth
client** so app-private Drive metadata is visible to both the studio and worker.

1. Add `http://localhost:8766/` as another Authorized redirect URI on that
   same Web OAuth client, and download its client JSON to the worker computer.
2. Run this helper from the repository root and sign in to the same Google
   account. The helper opens Google's sign-in page and saves the resulting
   authorization file automatically. No tokens are printed or copied manually.

```sh
python -m pip install -r editor/drive-requirements.txt
python -m editor.authorize_drive --client /secure/web-client.json --output /secure/editor.credentials.json
```

Keep the generated file outside Git. Existing worker files remain usable when
they were authorized through the same OAuth client as the studio.

## Start the worker

Install FFmpeg with ffprobe, Pillow, and `editor/drive-requirements.txt` on the
worker computer. Set the environment variables below without putting credentials
in shell command text. Set `GOOGLE_DRIVE_OAUTH_FILE` to the protected
authorization JSON created by the helper.

```text
GOOGLE_DRIVE_FOLDER_ID
GOOGLE_DRIVE_OAUTH_FILE
EDITOR_WORKSPACE_ID
```

Run from the repository root:

```sh
python -m editor.drive_worker
```

Optional `FFMPEG` and `FFPROBE` values select executable paths. The local lock
prevents two workers on the same computer. Do not start workers on multiple
computers for this Drive pilot. Interrupted jobs resume with a separate render
attempt, up to three attempts. Each attempt creates a usage record and unique
output files, preserving earlier successful previews.

The optional container uses the same three environment values. Mount the
credentials file read-only and point `GOOGLE_DRIVE_OAUTH_FILE` at the mounted
path.

```sh
docker build -f editor/Dockerfile.drive -t superagentk-editor-drive .
```

## Editing workflow

- Connect your Google account.
- Under **Footage and style files**, upload footage, a PNG logo, and a licensed
  font. Or register a file already directly inside the configured Drive folder
  using its Drive link. Register every source before using it in a plan.
- Under **Build the edit**, choose the output formats, enter confirmed title/CTA
  copy, edit speaker facts/consent, and select clips with their in/out times.
  Included rows play in the displayed order. Append rows for additional cuts.
  Confirm pause boundaries after listening to the original footage.
- **Validate and queue preview** checks the plan and saves it to Drive. A repeat
  submission of the same version reuses its jobs. Changed plans require a new
  version.
- **Library** shows queued, rendering, ready, or failed status per format. Retry
  a failed preview independently. **Revise this version** creates an editable
  copy with a higher version number.
- A completed preview opens in Google Drive for private playback and download.
  Its permissions are those of the folder; the app does not publish the file.

The upload control accepts up to 100 MB per file. Larger originals up to the
worker's 2 GB input bound can be placed in the folder through Drive and registered
by link. Automatic recursive folder imports and participant grouping are pending.
Speaker detection, transcription, agent drafting, word captions/translations,
review comments, measured quality gates and approved master exports are also
future milestones. This PR offers a manual preview workflow.

Drive plan/job records are application JSON files. Folder contents remain editable
by the Drive owner, so use the editor UI to revise versions and preserve old plans.
Do not edit queue JSON while the worker is running. Concurrent writers on multiple
Streamlit deployments and multiple worker hosts require a transactional queue
backend and are outside this pilot.

## Persistence and costs

Previews, files, plans and job/usage records live in Drive. Streamlit uses uploaded
file buffers in memory and writes no new editor SQLite database or local media
files. FFmpeg scratch files live only on the render worker and are deleted after
processing.

Render minutes are wall-clock processing time. Estimated USD is zero in this
local-worker pilot. Interrupted records show their status and need reconciliation
if exact time/cost accounting is required. Transcription and text-model usage tracking remains a later PRD milestone.

## Access without a studio password

The owner removed the extra studio password. EDITOR_ACCESS_PASSWORD is ignored
and can be removed from Streamlit Secrets. Interactive Google connections are
scoped to each browser session, including the OAuth handoff. The app does not
reuse another session's Google credentials.

A legacy GOOGLE_DRIVE_OAUTH table configures a shared server connection. With
that legacy configuration, anyone allowed to open the Streamlit app can use the
configured shared workspace. Remove that table to use individual Google sign-in.
