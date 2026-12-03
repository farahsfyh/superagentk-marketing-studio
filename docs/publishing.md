# Content queue and publishing

Open **Queue** from the local app header. Approve a ready draft, choose
**Schedule**, select the platforms and enter a time in your browser’s local
time zone. You can also choose **Approve and schedule** directly on a draft.
Use the calendar to filter the list by date. You can reschedule or unschedule
until the worker claims the post. Delete removes the item from the app’s queue
and leaves its rendered files and any external submission intact.

The **Brand profile → Publishing approval** setting defaults to **Review**.
**Auto** schedules new items as soon as all selected formats finish rendering.
Switching back to Review releases unclaimed auto-scheduled posts to drafts.
Owner-approved schedules remain active. The worker checks due items and receipts
every minute while the local app is running. It resumes work after restart.
It prefers the 9:16 render when available and otherwise uses the first selected
format.

**Scheduled** means a post is waiting for the worker or a submission retry.
**Submitted** means the workflow accepted the handoff. **Posted** means each
selected platform confirmed success. A terminal receipt with any platform
failure produces **Failed**, with success and error details retained for each
platform. A workflow that has yet to report all platforms stays Submitted.

## Start with Mock

With no publisher configuration, every workspace uses Mock. It writes one
receipt per Post ID under **local/outbox/** inside the data directory. Each
workspace can also explicitly select the mock publisher in the configuration
file. Keep the data directory private.

## Enable an existing n8n workflow

Set **EDITOR_PUBLISHER_CONFIG** to the path of a private, access-restricted JSON
file outside the repository before starting the local server. Put credentials in environment variables and reference those variable names
in the settings file. The top-level JSON keys are workspace IDs,
which are the brand kit IDs in the local state. Each record accepts the fields
below. Start one app process per data directory and use a dedicated sheet tab per
installation and workspace. Keep the destination settings stable while work is
pending.

| Setting | Purpose |
| --- | --- |
| `publisher` | `mock` (default), `sheet`, or `webhook`. |
| `platforms` | List using `FB`, `IG`, `TikTok`, `LinkedIn`, `X`, and `Threads`. The default is all six. For Sheet, this must match the platforms the n8n tab workflow actually publishes to. |
| `drive_folder` | ID or link of the private Google Drive folder used for MP4s. Required for Sheet and Webhook. |
| `oauth_env` | Name of an environment variable containing a JSON Google authorized-user credential object with a refresh token and access to the folder and, for Sheet, the spreadsheet. Authorize the relevant Drive and Sheets scopes, enable the APIs, and install the Google client dependencies from `editor/drive-requirements.txt`. |
| `sheet_id`, `sheet_tab` | Spreadsheet ID or link and exact tab name. Required for Sheet. |
| `webhook_url_env` | Name of an environment variable containing the n8n HTTPS webhook URL. A URL without secrets can also use `webhook_url` directly. Plain HTTP is accepted for loopback only. Required for Webhook. |
| `webhook_token_env` | Name of an environment variable holding the optional outbound bearer token. |
| `callback_token_env` | Name of an environment variable holding the bearer token required on asynchronous callbacks. |

Drive retains its existing permissions. Give the n8n account authorized read
access to the private folder and have the workflow fetch the video with that
account. The app creates no public permission.

### Sheet

Create these exact row-one headers in order:

```text
Post ID | Media Type | Video URL | Caption | Caption (Twitter) | Status | Schedule At | Posted At | Result
```

The app appends a RAW row with Media Type `Video`, Status `Scheduled`, the
UTC schedule, and a video link of the form
`https://drive.google.com/uc?export=download&id={FILE_ID}`. Configure n8n to
deduplicate by Post ID and update the same row. For a receipt, write the
timestamp to **Posted At** and JSON into **Result** as shown below. A **Posted
At** value alone confirms all configured platforms. For mixed or failed results,
write the result metadata and timestamp in the same workflow operation so the
sync can observe the correct per-platform result.

### Webhook

The POST body is a JSON object with the same nine field names. The app sends
`X-Post-Platforms` as a comma-separated list and `Idempotency-Key` as a
stable key. Deduplicate requests by that key before executing any social action.
Return a 2xx response after accepting the request. A receipt can be returned
in that response or sent later from a trusted process that has loopback
access to this app. The local editor continues to bind only to loopback.

For async delivery, POST to `/api/queue/callback` using
`Content-Type: application/json`, the original `Idempotency-Key`, and
`Authorization: Bearer <callback_token>`. Use this receipt shape for both
synchronous and asynchronous results. On Sheets, put the object under
`Result` into the Result cell as JSON.

```json
{
  "Post ID": "A000001",
  "Posted At": "2026-12-03T08:01:00+00:00",
  "Result": {
    "IG": {"status": "posted"},
    "X": {"status": "failed", "error": "Account disconnected"}
  }
}
```

Receipts may be partial. Each confirmation of a successful platform needs a
Posted At value. Send only user-facing error messages in Result because the app
stores and displays them. A webhook ACK without a receipt leaves the item
Submitted until a callback arrives.

## Persistence and retries

Startup applies `migrate_queue` to add the versioned sequence and installation
identity. Existing approval and render records are preserved and old approvals
wait for explicit scheduling. Queue updates, delivery keys, Drive reservations,
retry times and platform receipts persist in the local state. Post IDs use
`A` plus six digits and are never reused within a data directory.

Transient submissions use up to five attempts with exponential delays. The
Drive MP4 keeps a reserved file ID across attempts. Sheet retries look up the
Post ID and its Drive URL before appending. Webhook retries reuse the same
idempotency key. The n8n workflow still owns destination deduplication,
especially if a timeout obscures whether a request was accepted. Review the
workflow history before creating a replacement for a failed external delivery.

Provider references are the [Sheets values append API](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/append)
and [Drive pre-generated file IDs](https://developers.google.com/workspace/drive/api/guides/create-file).
