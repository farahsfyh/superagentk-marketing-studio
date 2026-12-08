"""Server-owned catalog and chip validation for the supplied source templates."""

import copy, json, re
from pathlib import Path
from .plan import require

ROOT = Path(__file__).resolve().parents[1] / "studio_engine"
GLOBAL = {
    "size": ["9:16", "1:1", "4:5", "16:9"],
    "length": ["15s", "30s", "60s"],
    "tone": ["funny", "bold", "heartwarming", "dramatic"],
    "pace": ["chill", "upbeat", "hype"],
    "style": ["flat", "clay", "anime", "comic", "corporate"],
    "lang": ["en", "ms", "zh", "bilingual"],
    "music": ["auto", "upload"],
}
SPECS = [
    (
        "01-story-from-website",
        "Story from your website",
        "A real product stars in an animated rescue story.",
        "Add your website link",
        {
            "hero": ["customer", "staff", "mascot"],
            "setting": ["nightmarket", "cafe", "office", "home", "kampung"],
        },
    ),
    (
        "02-numbers-that-hit",
        "Numbers that hit",
        "Bring sourced numbers to life with counters, charts and rankings.",
        "Add a link, report, sheet or pasted numbers",
        {
            "highlight": ["auto", "first", "largest", "last"],
            "chartStyle": ["columns", "ranking", "pictogram"],
            "hideExactRM": [True, False],
        },
    ),
    (
        "03-screen-to-showcase",
        "Screen to showcase",
        "Show real screens inside moving device cards and callouts.",
        "Add a screen recording or screenshots",
        {
            "device": ["browser", "laptop", "phone"],
            "callouts": ["busy", "minimal"],
            "autoBlur": [True, False],
        },
    ),
    (
        "04-quiz-drop",
        "Quiz drop",
        "Turn checkable facts into a countdown-and-reveal quiz.",
        "Add a topic, link or document",
        {
            "format": ["mixed", "multiple choice", "myth or fact", "guess the number"],
            "difficulty": ["easy", "tricky"],
            "revealStyle": ["burst", "stamp", "confetti"],
        },
    ),
    (
        "05-talking-head-remix",
        "Talking-head remix",
        "Tight speech edits, timed captions and keyword pop-ups.",
        "Add one talking-head video",
        {
            "captionStyle": ["bold pop", "clean", "boxed"],
            "cutPace": ["punchy", "natural"],
            "emoji": [True, False],
        },
    ),
    (
        "06-document-to-explainer",
        "Document to explainer",
        "Explain a real procedure with animated steps and a checklist.",
        "Add a document, image, link or pasted text",
        {
            "audience": ["new staff", "customers", "management"],
            "voiceover": [False, True],
        },
    ),
    (
        "07-recap-story-arc",
        "Recap with a story arc",
        "Give event photos and clips a beginning, a moment and an ending.",
        "Add event photos or clips",
        {
            "musicMood": ["auto", "house", "lofi", "quirky", "upload"],
            "motion": ["film", "kenburns", "shake"],
            "dateStamp": ["off", "bottom-right", "title"],
            "ending": ["CTA", "upcoming event"],
        },
    ),
]
MIGRATIONS = {
    "countdown": {"template": "recap-story-arc", "ending": "upcoming event"},
    "event-recap": {"template": "recap-story-arc"},
    "showcase-tour": {"template": "screen-to-showcase"},
    "testimonial-quote": {"template": "talking-head-remix"},
    "tips-explainer": {"templates": ["quiz-drop", "document-to-explainer"]},
}


def catalog(brand=None):
    rows = []
    for folder, name, description, prompt, extra in SPECS:
        defaults = json.loads(
            (ROOT / "templates" / folder / "defaults.json").read_text(encoding="utf-8")
        )
        defaults.pop("template", None)
        defaults.update({k: v[0] for k, v in extra.items()})
        defaults["music"] = "auto"
        if folder.startswith("06-"):
            defaults["audience"] = "customers"
        if folder.startswith("07-"):
            defaults["dateStamp"] = "bottom-right"
        if brand:
            languages = brand.get("languages", [])
            if languages:
                defaults["lang"] = languages[0]
            defaults["tone"] = {
                "playful": "funny",
                "professional": "bold",
                "friendly": "heartwarming",
                "premium": "dramatic",
                "bold": "bold",
            }.get(brand.get("tone"), defaults["tone"])
        rows.append(
            {
                "id": folder[3:],
                "name": name,
                "description": description,
                "required_prompt": prompt,
                "engine": "source-v1",
                "duration": int(defaults["length"][:-1]),
                "defaults": defaults,
                "chips": {**GLOBAL, **extra},
                "formats": GLOBAL["size"],
                "folder": folder,
            }
        )
    return rows


def recipe(identifier):
    result = next((r for r in catalog() if r["id"] == identifier), None)
    require(result, "Choose a source template.")
    return result


def chips_for(identifier, provided, brand=None):
    row = next(r for r in catalog(brand) if r["id"] == identifier)
    require(
        isinstance(provided, dict) and set(provided) <= set(row["chips"]),
        "Invalid template chips.",
    )
    result = copy.deepcopy(row["defaults"])
    for key, value in provided.items():
        require(
            value in row["chips"][key] and type(value) == type(row["chips"][key][0]),
            "Choose a supported " + key + " chip.",
        )
        result[key] = value
    return result


def brand_object(profile):
    colours = profile.get("colours", {})
    return {
        "name": profile.get("business_name", ""),
        "primary": colours.get("accent", "#174f3d"),
        "secondary": colours.get("secondary", colours.get("accent", "#b6d47e")),
        "ink": colours.get("text", "#1c2d29"),
        "bg": colours.get("background", "#f6f7f3"),
        "card": colours.get("card", "#ffffff"),
        "on1": "#ffffff",
        "logo": "",
        "logoBg": colours.get("background", "#ffffff"),
    }


def migrate(state):
    """Add catalog version without altering any legacy project or profile snapshot."""
    version = state.get("source_template_version", 0)
    require(version in (0, 1), "Unsupported source template state.")
    if not version:
        state["source_template_version"] = 1
        state["template_migrations"] = copy.deepcopy(MIGRATIONS)


def install_previews(demo, source):
    from .render import probe
    from .source_preprocess import command

    source = Path(source).resolve()
    for folder, _, _, _, _ in SPECS:
        movie = source / "templates" / folder / "sample.mp4"
        require(movie.is_file(), "Missing sample video for " + folder)
        require(0 < probe(movie)["duration"] < 150, "Invalid source sample duration.")
        identifier = folder[3:]
        video_key = "local/template-previews/" + identifier + ".mp4"
        poster_key = "local/template-previews/" + identifier + ".jpg"
        demo.store.upload(video_key, movie, "video/mp4")
        command(
            ["-ss", "1", "-i", movie, "-frames:v", "1", demo.store.path(poster_key)]
        )
        demo.state.setdefault("template_previews", {})[identifier] = {
            "video_key": video_key,
            "thumbnail_key": poster_key,
        }
    demo.save()
