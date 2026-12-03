import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from editor.local import Demo


class BrandProfileTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def open_demo(self):
        demo = Demo(self.root)
        self.addCleanup(demo.pool.shutdown)
        self.addCleanup(demo.transcription_pool.shutdown)
        return demo

    def test_profiles_persist_and_context_omits_empty_fields(self):
        demo = self.open_demo()
        photo = 'local/assets/example.png'
        demo.state['assets'].append({'key': photo, 'kind': 'image'})
        kit = demo.save_brand_profile({'profile': {
            'business_name': ' 新芽 Studio ',
            'target_audience': 'Local makers',
            'products_or_services': [{'name': 'Design', 'price_optional': ' '}],
            'languages': ['zh', 'ms', 'zh'],
            'contact': {'whatsapp': ' 0123456789 ', 'email': ''},
            'photo_library': [{'asset_key': photo, 'tags': ['product']}],
        }})
        other = demo.save_brand_profile({'profile': {'business_name': 'Second client'}})
        reopened = self.open_demo()
        expected = {
            'business_name': '新芽 Studio',
            'target_audience': 'Local makers',
            'products_or_services': [{'name': 'Design'}],
            'languages': ['zh', 'ms'],
            'contact': {'whatsapp': '0123456789'},
            'photo_library': [{'asset_key': photo, 'tags': ['product']}],
        }
        context = reopened.brand_context(kit['id'])
        self.assertEqual(context, expected)
        context['contact'].clear()
        self.assertEqual(reopened.brand_context(kit['id']), expected)
        self.assertEqual(reopened.brand_context(other['id']), {'business_name': 'Second client'})
        self.assertEqual(reopened.state['brand_kits'][kit['id']]['profile']['approval'], 'review')
        edited = reopened.save_brand_profile({'workspace_id': kit['id'], 'profile': {
            **expected, 'contact': {'website': 'www.example.org'}, 'approval': 'auto',
            'photo_library': [{'asset_key': photo}],
        }})
        self.assertEqual(edited['id'], kit['id'])
        self.assertEqual(edited['brand']['website'], 'www.example.org')
        self.assertEqual(self.open_demo().state['brand_kits'][kit['id']]['profile']['approval'], 'auto')
        self.assertEqual(len(reopened.state['brand_kits']), 2)

    def test_legacy_migration_preserves_editor_payload_and_no_invented_name(self):
        kit = {
            'id': 'legacy', 'name': 'Internal kit label',
            'brand': {'name': '', 'website': 'www.example.org', 'cta': 'Call us'},
            'settings': {'palette': 'paper', 'font': 'clean', 'logo_opacity': 0.8},
        }
        record = self.root / 'state.json'
        record.write_text(json.dumps({'brand_kits': {'legacy': kit}, 'assets': [], 'jobs': [],
                                      'projects': {'draft': {'keep': True}}}), encoding='utf-8')
        demo = self.open_demo()
        migrated = demo.state['brand_kits']['legacy']
        self.assertEqual({key: migrated[key] for key in kit}, kit)
        self.assertEqual(demo.state['projects'], {'draft': {'keep': True}})
        self.assertEqual(demo.state['brand_profile_version'], 1)
        self.assertEqual(demo.brand_context('legacy'), {
            'contact': {'website': 'www.example.org'}, 'default_cta': 'Call us',
            'font_id': 'clean', 'colours': {'background': '#f6f1e8', 'text': '#172b35', 'accent': '#d85839'},
        })
        self.assertEqual(self.open_demo().state, demo.state)

    def test_example_is_explicit_and_idempotent(self):
        demo = self.open_demo()
        self.assertEqual(demo.state['brand_kits'], {})
        example = demo.save_brand_profile({'example': True})
        self.assertEqual(demo.save_brand_profile({'example': True}), example)
        context = demo.brand_context(example['id'])
        self.assertEqual(context['languages'], ['ms', 'en'])
        self.assertIn('independently unverified', context['claims'][0])
        self.assertEqual(context['contact'], {'website': 'www.aitraining2u.com'})

    def test_invalid_updates_leave_stored_profile_intact(self):
        demo = self.open_demo()
        kit = demo.save_brand_profile({'profile': {'business_name': 'My business'}})
        invalid_fields = [
            {'languages': ['fr']}, {'tone': 'unknown'}, {'approval': False},
            {'contact': {'website': 'javascript:alert(1)'}}, {'colours': {'text': '#123'}},
            {'products_or_services': [{'price_optional': 'RM 100'}]},
            {'photo_library': [{'asset_key': 'local/assets/missing.png', 'tags': ['team']}]},
        ]
        for fields in invalid_fields:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                demo.save_brand_profile({'workspace_id': kit['id'],
                                         'profile': {**kit['profile'], **fields}})
        self.assertEqual(demo.state['brand_kits'][kit['id']], kit)
