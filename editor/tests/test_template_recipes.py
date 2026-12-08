import copy
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from unittest.mock import patch

from editor.local import Demo, handler
from editor.plan import PlanError
from editor.template_recipes import fill_prompt, load_recipes, validate_recipe


STARTER_INPUTS = {
    'before-after': {'change': 'Added a second practice station'},
    'countdown': {'event': 'Open day', 'date': '2027-01-15'},
    'event-recap': {'event': 'Workshop', 'highlights': 'Practised writing briefs', 'audience': 'New trainers'},
    'promo-offer': {'offer': 'Free introduction', 'date': '2027-02-15', 'cta': 'Send us a message'},
    'showcase-tour': {},
    'testimonial-quote': {'quote_1': 'The exercise helped me write my first brief.'},
    'tips-explainer': {'topic': 'Preparing a workshop brief'},
}


class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.recipes = {recipe['id']: recipe for recipe in load_recipes()}
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.demo = Demo(root.name)
        self.addCleanup(self.demo.transcription_pool.shutdown)
        self.addCleanup(self.demo.pool.shutdown)

    def test_fill_each_starter_with_seeded_brand_context(self):
        kit = self.demo.save_brand_profile({'example': True})
        context = self.demo.brand_context(kit['id'])
        for identifier, inputs in STARTER_INPUTS.items():
            with self.subTest(template=identifier):
                recipe = self.recipes[identifier]
                photos = [{'description': 'Training room'}] * recipe['photos']['min']
                instruction = fill_prompt(recipe, context, inputs, photos)
                for value in ['AITraining2U', 'Training room', *inputs.values()]:
                    self.assertIn(value, instruction)
                self.assertIn('["ms", "en"]', instruction)
                self.assertNotIn('{{', instruction)
                if identifier == 'showcase-tour':
                    self.assertIn('www.aitraining2u.com', instruction)
        self.assertEqual(kit['profile']['approval'], 'review')

    def test_required_optional_and_invalid_inputs(self):
        promo = self.recipes['promo-offer']
        with self.assertRaisesRegex(PlanError, 'Promotion details'):
            fill_prompt(promo, {}, {'offer': '   '}, ['photo'])
        with self.assertRaisesRegex(PlanError, 'Date to feature in the promotion'):
            fill_prompt(promo, {}, {**STARTER_INPUTS['promo-offer'], 'date': '2027-02-30'}, ['photo'])
        with self.assertRaisesRegex(PlanError, '2 to 2 photos'):
            fill_prompt(self.recipes['before-after'], {}, STARTER_INPUTS['before-after'], ['photo'])
        quote = '{{brand.business_name}} is a string in my input'
        result = fill_prompt(self.recipes['testimonial-quote'], {'business_name': 'AITraining2U'},
                             {'quote_1': quote}, ['photo'])
        self.assertIn(json.dumps(quote), result)
        self.assertIn('null, null', result)

    def test_invalid_files_and_placeholders_are_rejected(self):
        good = self.recipes['promo-offer']
        for change in ({'schema_version': 1}, {'formats': ['9:16', '9:16']}, {'voiceover': 0},
                       {'photos': {'min': 3, 'max': 1}}, {'inputs': good['inputs'] * 2}, {'duration': '15'},
                       {'prompt': {**good['prompt'], 'scene_rules': '{{inputs.unknown}}'}}):
            with self.subTest(change=change), self.assertRaises(PlanError):
                validate_recipe({**good, **change})
        with TemporaryDirectory() as root:
            Path(root, 'wrong-id.json').write_text(json.dumps(good), encoding='utf-8')
            with self.assertRaisesRegex(PlanError, 'wrong-id.json: Recipe ID must match'):
                load_recipes(Path(root))
        advanced = self.recipes['class-recap']
        with self.assertRaisesRegex(PlanError, 'Advanced layouts cannot contain recipe prompts'):
            validate_recipe({**advanced, 'metadata': [{'caption_prompt': 'Private'}]})

    def test_http_catalogs_remove_prompt_text_and_separate_modes(self):
        loaded = copy.deepcopy(list(self.recipes.values()))
        for recipe in loaded:
            recipe['look_defaults']['metadata'] = [{'prompt': 'Nested private instruction',
                                                     'caption_prompt': 'Nested private caption'}]
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler(self.demo))
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_port}'
        with patch('editor.local.load_recipes', return_value=loaded):
            for suffix in ('', '/advanced'):
                with self.subTest(suffix=suffix), urlopen(base + '/api/catalog' + suffix) as response:
                    body = response.read().decode()
                    data = json.loads(body)
                    for key in ('"prompt"', '"caption_prompt"', 'Nested private', 'Workspace facts',
                                'Write a short social caption'):
                        self.assertNotIn(key, body)
                    if suffix:
                        self.assertEqual(len(data['templates']), 6)
                        self.assertEqual({mode['id'] for mode in data['modes']}, {'mix', 'interview', 'soft', 'song'})
                    else:
                        from editor.source_templates import catalog as source_catalog
                        self.assertEqual({item['id'] for item in data['templates']}, {item['id'] for item in source_catalog()})
                        self.assertEqual(len(data['templates']), 7)
                        self.assertNotIn('modes', data)
                        self.assertTrue(all('modes' not in item for item in data['templates']))
                        self.assertTrue(all('preview' not in item for item in data['templates']))
