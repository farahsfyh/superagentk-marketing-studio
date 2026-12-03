from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from editor import captions, music, narration
from editor.director_state import DirectorState
from editor.local import LocalStore
from editor.plan import PlanError


class CaptionTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = DirectorState(self.root)
        config = patch.dict('os.environ', {'AUTOPILOT_TEXT_PROVIDER': 'mock'})
        config.start()
        self.addCleanup(config.stop)

    def test_caption_contract_and_exact_quote(self):
        recipe = {'id': 'testimonial-quote', 'caption_prompt': 'Use only supplied quotations.'}
        quote = '“Mesra dan mudah difahami.”'
        brand = {'languages': ['ms'], 'default_cta': 'Hubungi kami',
                 'contact': {'website': 'https://example.com'},
                 'hashtags': ['#StudioSaya', '#studioSaya', 'Bengkel Saya']}
        plan = {'title': quote, 'cta': 'Lihat', 'scenes': [{'headline': quote, 'subline': ''}]}
        result = captions.generate(self.state, 'workspace', recipe, brand, {'quote_1': quote}, plan)
        hook, body, cta, website, tags = result['caption_long'].split('\n\n')
        self.assertEqual(hook, 'Lihat lebih dekat')
        self.assertLessEqual(len(hook), 140)
        self.assertEqual(body, quote)
        self.assertEqual(cta, brand['default_cta'])
        self.assertEqual(website, brand['contact']['website'])
        self.assertEqual(tags.split()[:2], ['#StudioSaya', '#BengkelSaya'])
        self.assertTrue(5 <= len(tags.split()) <= 8)
        self.assertIn(quote, result['caption_short'])
        self.assertLessEqual(len(result['caption_short']), 280)

    def test_short_caption_never_splits_url_word_sentence_or_quote(self):
        hook = 'A' * 140
        details = ['First sentence. ' + 'Longword ' * 75, 'Quotation ' * 50]
        website = 'https://example.com/' + 'x' * 300
        short = captions.compose_short(hook, details, '', website, ['#Studio'], {details[1]})
        self.assertEqual(short, hook + '\n\nFirst sentence.\n\n#Studio')
        self.assertLessEqual(len(short), 280)
        self.assertEqual(captions.fit('第一句。第二句很长。', 6), '第一句。')
        self.assertEqual(captions.fit('“First.” Second and long', 9), '“First.”')
        self.assertEqual(captions.fit('OneLongWord', 8), '')

    def test_provider_cannot_add_a_customer_quote(self):
        recipe = {'id': 'testimonial-quote', 'caption_prompt': 'Use the entered quote.'}
        quote = 'Clear and helpful.'
        plan = {'title': quote, 'cta': 'See more', 'scenes': [{'headline': quote, 'subline': ''}]}

        class InventedQuote:
            provider = 'mock'
            model = 'test'

            def generate_json(self, *args, **kwargs):
                return {'hook': 'Take a closer look', 'details': ['I doubled my sales.']}

        with patch.object(captions.Selection, 'adapter', return_value=InventedQuote()):
            result = captions.generate(self.state, 'workspace', recipe, {}, {'quote_1': quote}, plan)
        self.assertIn(quote, result['caption_long'])
        self.assertNotIn('doubled', result['caption_long'])
        with self.state.connection() as connection:
            self.assertEqual(connection.execute('SELECT status FROM usage').fetchone()[0], 'invalid_output')

    def test_music_rotation_and_narration_sync(self):
        for mood in ('gentle', 'uplifting', 'energetic'):
            first = music.choose(mood, None)
            second = music.choose(mood, first['file'])
            self.assertNotEqual(first['file'], second['file'])
            self.assertEqual(second['licence'], 'CC0-1.0')
            self.assertTrue((music.LIBRARY / second['file']).is_file())
        store = LocalStore(self.root)
        scene = {'in': 1, 'out': 3, 'headline': 'Take a closer look'}
        with patch.dict('os.environ', {'AUTOPILOT_TTS_PROVIDER': 'mock'}):
            key, overlays = narration.render(store, 'item', {'language': 'en', 'scenes': [scene]},
                                             intro=1.25, outro=2.25)
            self.assertTrue(store.path(key).is_file())
            self.assertEqual(overlays[0]['start'], 1.25)
            self.assertLess(overlays[0]['end'], 2.25)
            with self.assertRaisesRegex(PlanError, 'Narration exceeds'):
                narration.render(store, 'short', {'language': 'en', 'scenes': [dict(scene, out=1.01)]})
