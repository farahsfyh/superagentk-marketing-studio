# Source template integration map

- Local server/API/media allowlist and persisted jobs: `editor/local.py`.
- Existing one-click generation, immutable profile snapshots and approval: `editor/content.py`.
- Providers, usage ledger and model configuration: `providers/`, `editor/director_state.py`.
- Existing catalog and retained old render recipes: `editor/template_recipes.py`, `templates/recipes/`.
- Picker, creation form, results and queue: `editor/local_ui/content.js`; navigation: `app.js`.
- Private existing projects/assets/previews: `.editor-local/state.json`, `.editor-local/local/`.
- New supplied engine/specs: `studio_engine/`; source extraction and jobs will be isolated from legacy render paths.

The seven old recipe IDs remain readable. Their projects and media are not rewritten. Only the new picker uses the new catalog. Sample customer photos, source recordings and frame sequences stay in private local storage, outside Git. No Streamlit deployment is part of this local implementation.
