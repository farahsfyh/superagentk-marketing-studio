"""Load server-only recipes and substitute workspace data into their prompts."""
import json
import re
from datetime import date
from pathlib import Path

from .plan import FORMATS, PlanError, number, require

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / 'templates'
IDENTIFIER = re.compile(r'[a-z][a-z0-9-]*')
FIELD = r'[a-z][a-z0-9_]*'
PLACEHOLDER = re.compile(r'{{(photos|brand\.' + FIELD + r'(?:\.' + FIELD + r')*|inputs\.' + FIELD + r')}}')
PROMPT_FIELDS = ('system', 'scene_rules', 'language_rules')
PRIVATE_FIELDS = ('prompt', 'caption_prompt')


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def choices(values, allowed):
    return (isinstance(values, list) and bool(values)
            and all(isinstance(value, str) and value in allowed for value in values)
            and len(values) == len(set(values)))


def bounds(value):
    return (isinstance(value, dict) and type(value.get('min')) is int
            and type(value.get('max')) is int and 1 <= value['min'] <= value['max'] <= 40)


def validate_recipe(recipe):
    require(isinstance(recipe, dict) and type(recipe.get('schema_version')) is int
            and recipe['schema_version'] == 2, 'Expected recipe schema version 2.')
    identifier = recipe.get('id')
    require(isinstance(identifier, str) and IDENTIFIER.fullmatch(identifier), 'Invalid recipe ID.')
    require(recipe.get('audience') in ('starter', 'advanced'), 'Invalid recipe audience.')
    for field in ('name', 'description', 'text_style', 'music_mood'):
        require(nonblank(recipe.get(field)), f'Invalid {field}.')
    for field in ('guidance', 'photo_guidance'):
        require(field not in recipe or (nonblank(recipe[field]) and len(recipe[field]) <= 600),
                f'Invalid {field}.')
    require(choices(recipe.get('media'), ('image', 'video')), 'Invalid media types.')
    require(choices(recipe.get('modes'), ('mix', 'song', 'soft', 'interview')), 'Invalid modes.')
    duration = recipe.get('duration')
    require(number(duration) and 0 < duration <= 95, 'Invalid duration.')
    limits = recipe.get('duration_range')
    if limits is not None:
        require(isinstance(limits, dict) and number(limits.get('min')) and number(limits.get('max'))
                and 0 < limits['min'] <= duration <= limits['max'] <= 95, 'Invalid duration range.')
    require(recipe.get('pace') in ('relaxed', 'normal', 'fast'), 'Invalid pace.')
    transition = recipe.get('transition')
    require(isinstance(transition, dict) and transition.get('type') in ('cut', 'fade', 'slideleft')
            and number(transition.get('seconds')) and 0 <= transition['seconds'] < duration, 'Invalid transition.')
    effects = recipe.get('effects')
    require(effects == [] or choices(effects, ('zoom', 'mono', 'warm')), 'Invalid effects.')
    require(bounds(recipe.get('media_slots')), 'Invalid media slots.')
    look = recipe.get('look_defaults')
    require(isinstance(look, dict) and all(nonblank(look.get(key)) for key in ('font', 'palette', 'text_preset'))
            and type(look.get('font_weight')) is int and number(look.get('font_scale'))
            and look['font_scale'] > 0 and type(look.get('text_shadow')) is bool, 'Invalid look defaults.')

    require(recipe.get('output') in ('video', 'image', 'carousel'), 'Invalid output type.')
    require(choices(recipe.get('formats'), FORMATS), 'Invalid output formats.')
    require(all(type(recipe.get(field)) is bool for field in ('voiceover', 'music')), 'Invalid audio settings.')
    photos = recipe.get('photos')
    require(bounds(photos), 'Invalid photo limits.')
    tags = photos.get('preferred_tags')
    require(tags == [] or choices(tags, ('product', 'team', 'event', 'location', 'customer')), 'Invalid photo tags.')
    fields = recipe.get('inputs')
    require(isinstance(fields, list) and len(fields) <= (6 if identifier == 'testimonial-quote' else 4 if identifier == 'tips-explainer' else 3), 'Use at most three inputs, four for tips, or six for testimonials.')
    input_ids = set()
    for field in fields:
        require(isinstance(field, dict) and nonblank(field.get('id')) and re.fullmatch(FIELD, field['id'])
                and nonblank(field.get('label')) and field.get('type') in ('text', 'date')
                and type(field.get('required', False)) is bool, 'Invalid input field.')
        require(field['id'] not in input_ids, 'Duplicate input field.')
        input_ids.add(field['id'])
        for name in ('help', 'example'):
            require(name not in field or (nonblank(field[name]) and len(field[name]) <= 600),
                    f'Invalid input {name}.')
    if recipe['audience'] == 'advanced':
        require(recipe == public_recipe(recipe), 'Advanced layouts cannot contain recipe prompts.')
        return recipe
    prompt = recipe.get('prompt')
    require(isinstance(prompt, dict) and all(nonblank(prompt.get(key)) for key in PROMPT_FIELDS),
            'Missing prompt instructions.')
    examples = prompt.get('examples')
    require(isinstance(examples, list) and all(nonblank(example) for example in examples), 'Invalid prompt examples.')
    require(nonblank(recipe.get('caption_prompt')), 'Missing caption instructions.')
    for part in [*(prompt[key] for key in PROMPT_FIELDS), *examples, recipe['caption_prompt']]:
        stripped = PLACEHOLDER.sub('', part)
        require('{{' not in stripped and '}}' not in stripped, 'Invalid prompt placeholder.')
        for variable in PLACEHOLDER.findall(part):
            if variable.startswith('inputs.'):
                require(variable.split('.')[1] in input_ids, f'Unknown prompt input {variable}.')
    return recipe


def load_recipes(directory=TEMPLATE_DIR):
    """Fail with the filename and a validation message if an installed recipe is invalid."""
    recipes = []
    # Older local servers read the root files directly. Keep private starter recipes one level down.
    paths = [*sorted(directory.glob('*.json')), *sorted((directory / 'recipes').glob('*.json'))]
    for path in paths:
        try:
            recipe = validate_recipe(json.loads(path.read_text(encoding='utf-8')))
            require(recipe['id'] == path.stem, 'Recipe ID must match the filename.')
            expected_audience = 'advanced' if path.parent == directory else 'starter'
            require(recipe['audience'] == expected_audience, 'Starter recipes belong in the recipes subdirectory.')
        except (OSError, ValueError) as error:
            detail = str(error) if isinstance(error, PlanError) else 'Could not read recipe JSON.'
            raise PlanError(f'{path.name}: {detail}') from error
        recipes.append(recipe)
    return recipes


def public_recipe(value):
    """Remove private prompt fields at every depth before serializing a catalog."""
    if isinstance(value, dict):
        return {key: public_recipe(item) for key, item in value.items() if key not in PRIVATE_FIELDS}
    if isinstance(value, list):
        return [public_recipe(item) for item in value]
    return value


def fill_prompt(template, brand_context, inputs, photo_descriptions) -> str:
    """Expand placeholders once, with supplied values encoded as JSON data."""
    require(template.get('audience') == 'starter', 'Choose a starter recipe.')
    require(isinstance(brand_context, dict) and isinstance(inputs, dict), 'Expected brand context and template inputs.')
    values = {}
    for field in template['inputs']:
        label = field['label']
        value = inputs.get(field['id'], '')
        require(isinstance(value, str), f'Invalid value for "{label}".')
        value = value.strip()
        require(value or not field.get('required'), f'Enter a value for "{label}".')
        if value and field['type'] == 'date':
            try:
                require(date.fromisoformat(value).isoformat() == value, f'Use YYYY-MM-DD for "{label}".')
            except ValueError as error:
                raise PlanError(f'Enter a valid date (YYYY-MM-DD) for "{label}".') from error
        values[field['id']] = value or None

    limits = template['photos']
    require(isinstance(photo_descriptions, list) and limits['min'] <= len(photo_descriptions) <= limits['max'],
            f'Choose {limits["min"]} to {limits["max"]} photos.')

    def substitute(match):
        variable = match[1]
        if variable == 'photos':
            value = photo_descriptions
        else:
            root, *path = variable.split('.')
            value = values if root == 'inputs' else brand_context
            for key in path:
                value = value.get(key) if isinstance(value, dict) else None
        return json.dumps(value, ensure_ascii=False)

    prompt = template['prompt']
    parts = [prompt[key] for key in PROMPT_FIELDS]
    if prompt['examples']:
        parts.append('Structural examples:\n' + '\n'.join(prompt['examples']))
    return PLACEHOLDER.sub(substitute, '\n\n'.join(parts))
