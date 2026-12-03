# SuperAgentK Agent API

Run the agent listener and the operator editor on separate loopback ports. The agent listener uses one private state directory, photo library, brand profile, render executor, ledger and outbox per workspace. A workspace key can upload photos, generate and review content, commit approval, schedule posts and read results for that workspace. Treat the key as a publishing credential. The password-free editor remains a local operator tool on its own port.

## Operator setup

Use the same Python, Pillow, FFmpeg and FFprobe setup as the [local editor](../editor/LOCAL_DEMO.md). Set Mock for the first run. Create a private data directory and a separate private secrets directory outside the repository. Make both directories accessible only to the operator account. On Windows, make sure new files inherit those directory restrictions.

Save a profile as UTF-8 JSON. Use business facts supplied and authorized by the workspace owner.

```json
{
  "business_name": "Example Studio",
  "one_line_description": "Ceramics workshops",
  "languages": ["en"],
  "default_cta": "See our studio",
  "approval": "review"
}
```

With the agent listener stopped, provision one workspace at a time. The workspace ID is lowercase, starts with a letter and has at most 48 letters, digits or hyphens. The name `local` is reserved. The command creates a fresh workspace and writes the one-time key to the specified file, which must not exist. Import that value into your agent's credential store. The registry stores only its SHA-256 digest. Stop the agent listener before changing a workspace profile or restoring state from backup.

```powershell
$env:AUTOPILOT_TEXT_PROVIDER = 'mock'
$env:AUTOPILOT_VISION_PROVIDER = 'mock'
python -m editor.local --data C:/private/autopilot-data --provision-workspace studio C:/private/profile.json C:/private/keys/studio.key
python -m editor.local --data C:/private/autopilot-data --agent-only --port 8766
```

Use `--workspace-profile studio C:/private/profile.json` in place of `--agent-only` to update the profile offline. Provide a complete profile. Omitting `photo_library` preserves the uploaded library. To set tags or change library membership, use `photo_library` entries with `asset_key` from the agent photo list and optional `tags`. An optional `logo_asset_key` can refer to an uploaded image in that workspace. Explicitly set `approval: "auto"` only with the owner's authorization. Omitting approval chooses review.

Set `EDITOR_PUBLISHER_CONFIG` to an operator-controlled JSON file indexed by workspace ID. It controls publisher, platforms and local best times. Mock is the default. `generation_cap_usd` overrides `AUTOPILOT_WORKSPACE_CAP_USD` for that workspace, and `generation_concurrency` can limit active renders independently. Publisher secrets must use environment-variable references. See the [publisher settings](publishing.md) and [provider settings](render-plan.md#provider-settings). Publisher configuration and credentials are managed outside the Agent API. The webhook callback route is `POST /api/agent/callbacks/{workspace_id}`. Give each workspace a distinct callback token and send the original delivery idempotency key. The receiver validates the workspace, callback token, delivery and publisher destination.

### Network and storage boundary

Both listeners bind to `127.0.0.1`. The editor listener trusts local operators. Keep it off any public ingress. For authorized remote machine clients, put a TLS gateway in front of the dedicated agent listener, enforce body, request and connection limits there, forward only the documented routes and set the upstream Host to the agent listener's loopback address and port. Keep headers containing keys out of access logs. Rate limits in the agent process are per workspace and reset on restart. Run one listener per data directory. This is a loopback machine API with a documented gateway boundary. The repository does not provide hosted tenant login or a public multi-client UI.

Legacy editor state receives `workspace_scope: {"version": 1, "id": "local"}` in place. Existing project IDs, files, brand profiles, examples, schedules and ledger data stay with the local editor. Provisioned workspaces get fresh private roots under the data directory. Upload photos separately to each workspace you authorize to use them. Back up private data and the hashed registry separately from the one-time key files. Keep all of them out of source control.

## Routes

Send `Authorization: Bearer <workspace-id>.<secret>` on each agent call, including media downloads. Cross-workspace identifiers resolve as 404. Rejected or missing credentials return 401. Each workspace can make up to 60 requests in a rolling minute. A 429 response provides `Retry-After: 60`. JSON bodies are limited to 1 MiB. The callback uses publisher credentials and a 64 KiB body limit. Full request and response definitions are in [OpenAPI 3.1](openapi-agent.json).

| Method and path | Successful response |
| --- | --- |
| `GET /api/agent/templates` | 200 with starter template IDs, names, descriptions, inputs, photo counts and supported ratios. |
| `POST /api/assets?name=photo.jpg` | 201 with an opaque photo key and authenticated download URL. Send raw JPEG, PNG or WebP bytes, up to 10 MiB and 40 megapixels. The photo joins the workspace library automatically. The library holds up to 500 uploads. |
| `GET /api/agent/assets` | 200 with the workspace's uploaded photos. |
| `GET /api/agent/media/photos/{id}` | 200 with the original photo, or 206 for a byte range. |
| `POST /api/agent/content` | 202 with a `content_id`. Give `template_id`, `inputs`, explicit photo IDs or `"auto"` in `asset_keys`, `formats` and `permission: true`. An optional `schedule_at` is a future timestamp with a UTC offset. |
| `GET /api/agent/content/{id}` | 200 with progress, posting status, video URLs, caption variants, the schedule and per-platform posting status. |
| `GET /api/agent/media/videos/{id}` | 200 with the rendered MP4, or 206 for a byte range. |
| `POST /api/agent/content/{id}/approve` | 200 with content status. Send `{}` to use the saved schedule or post as soon as the worker can. Include `schedule_at` to choose another time. Campaign items without a timestamp override use their planned deliveries. |
| `POST /api/agent/campaigns` | 201 with a dated plan. Send `brief`, `platforms`, `start`, `end` and `permission: true`. Optional `rate`, `templates` and reviewed `inputs` supply details that the brief may leave ambiguous. |
| `GET /api/agent/campaigns/{id}` | 200 with the current plan, content IDs, reviewable inputs, photo IDs, dates and platform delivery groups. |
| `POST /api/agent/campaigns/{id}/accept` | 202. After review, send `{"accepted":["<content-id>"],"reviewed":true}` to start generation for selected rows. |
| `POST /api/agent/callbacks/{workspace_id}` | 200 with the updated delivery status. Uses the publisher callback token and original idempotency key. |

Use date-only strings for campaigns. Scheduling uses configured local best times in Kuala Lumpur. Campaign windows are 1–84 days inclusive, and cadence is 1–7 posts per week. A campaign plan does not generate media until accepted. With review approval, generated content remains a draft until approved. With automatic approval, the worker uses the requested time or approved campaign delivery groups as soon as generation succeeds.

For remote publishers, queue acceptance is reported as `submitted`. Check per-platform results to confirm posting. Retry network-dependent creates with care. Content and campaign creation assign new IDs on each successful request. Approving an already scheduled, submitted or posted item returns its current status. Media URLs require credentials on every request. Posting and generation use the editor's existing plan validation, usage ledger, approval and queue rules. Public responses omit private prompts, storage paths and publisher receipt error text.

## Mock smoke test with curl

The PowerShell helper passes the credential to curl through standard input. The account must have enough photos for the selected template. Upload two authorized stills for Before and after. Save the example request shown below as `draft.json`. Poll until `progress` is `ready`, then approve.

```powershell
$agentRoot = 'http://127.0.0.1:8766'
function Invoke-AgentCurl {
    $agentKey = (Get-Content -Raw -LiteralPath 'C:/private/keys/studio.key').Trim()
    ('header = "Authorization: Bearer {0}"' -f $agentKey) | curl.exe --silent --show-error --fail-with-body --config - @args
}
Invoke-AgentCurl "$agentRoot/api/agent/templates"
Invoke-AgentCurl "$agentRoot/api/assets?name=before.jpg" --data-binary '@before.jpg'
Invoke-AgentCurl "$agentRoot/api/assets?name=after.jpg" --data-binary '@after.jpg'
$draft = Invoke-AgentCurl "$agentRoot/api/agent/content" -H 'Content-Type: application/json' --data-binary '@draft.json' | ConvertFrom-Json
$contentUrl = "$agentRoot/api/agent/content/$($draft.content_id)"
Invoke-AgentCurl $contentUrl
Invoke-AgentCurl "$contentUrl/approve" -H 'Content-Type: application/json' --data-binary '{}'
Invoke-AgentCurl $contentUrl
```

```json
{
  "template_id": "before-after",
  "inputs": {"change": "New shelves"},
  "asset_keys": "auto",
  "formats": ["9:16"],
  "permission": true
}
```

The job should move from draft to scheduled to posted with Mock. The worker checks the queue about once per minute. Mock writes a receipt to the workspace's private outbox and makes no social publishing request.
