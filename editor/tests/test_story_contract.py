import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from editor.director import compile_story
from editor.local import LocalStore
from editor.plan import PlanError
from editor.qr import qr_image, website_url
from editor.render import ffmpeg
from editor.template_recipes import load_recipes
from editor.timeline import fonts
from editor.timeline_render import render_timeline


def story_fixture():
    template = next(r for r in load_recipes() if r['id'] == 'showcase-tour')
    plan = {'language': 'zh', 'title': '客户故事', 'cta': '了解更多', 'music_mood': 'gentle',
            'scenes': [{'asset_key':f'local/photo-{i}.jpg','in':i*5,'out':(i+1)*5,'headline':'客户故事','subline':'真实照片','emphasis_word':''} for i in range(3)]}
    brand = {'font_id':'clean','contact':{'website':'www.example.com'}}
    assets = [{'key':f'local/photo-{i}.jpg','kind':'image'} for i in range(3)]
    return plan, template, assets, brand


class StoryContractTests(unittest.TestCase):
    def test_supplied_website_only_and_safe_http_scheme(self):
        self.assertEqual(website_url('www.example.com'), 'https://www.example.com')
        for value in ('javascript:alert(1)', 'https://user:password@example.com', 'https://example.com/a b', ''):
            with self.subTest(value=value), self.assertRaises(PlanError): website_url(value)
        plan,template,assets,brand=story_fixture()
        timeline=compile_story(plan,template,assets,brand,'9:16')
        self.assertEqual(timeline['showcase_reel']['brand_profile']['contact']['website'],'www.example.com')
        self.assertNotIn('website_qr',timeline)
        self.assertEqual(timeline['duration'],15)
        self.assertEqual(len(timeline['story_cards']),2)
        timeline=compile_story(plan,template,assets,{},'9:16')
        self.assertFalse(timeline['showcase_reel']['brand_profile']['contact'])
        brand['contact']['website']='javascript:alert(1)'
        with self.assertRaises(PlanError):compile_story(plan,template,assets,brand,'9:16')

    def test_chinese_uses_available_cjk_and_preserves_uploaded_font(self):
        if 'cjk' not in fonts():self.skipTest('Install a CJK font.')
        plan,template,assets,brand=story_fixture()
        self.assertEqual(compile_story(plan,template,assets,brand,'9:16')['style']['font'],'cjk')
        assets.append({'key':'local/custom.ttf','kind':'font'})
        brand['font_id']='local/custom.ttf'
        self.assertEqual(compile_story(plan,template,assets,brand,'9:16')['style']['font'],'local/custom.ttf')

    def test_qr_has_quiet_border_and_integral_module_scaling(self):
        image=qr_image('www.example.com',240)
        self.assertLessEqual(image.width,240)
        self.assertEqual(image.width,image.height)
        self.assertEqual(image.getpixel((0,0)),(255,255,255,255))
        self.assertIn((0,0,0,255),set(image.getdata()))


@unittest.skipUnless(os.environ.get('FFMPEG'), 'Optional FFmpeg carousel smoke check.')
class StoryMediaContractTests(unittest.TestCase):
    def test_exported_carousel_preserves_the_supplied_website(self):
        with tempfile.TemporaryDirectory() as root:
            store=LocalStore(root);store.path('local').mkdir()
            for i in range(3):Image.new('RGB',(200,300),'#d85839').save(store.path(f'local/photo-{i}.jpg'))
            plan,template,assets,brand=story_fixture()
            timeline=compile_story(plan,template,assets,brand,'9:16')
            output=render_timeline(timeline,store,Path(root)/'render','preview')
            self.assertEqual(timeline['showcase_reel']['brand_profile']['contact']['website'],'www.example.com')
            self.assertEqual(output['duration'],15)
            ffmpeg(['-ss','14.5','-i',str(output['path']),'-frames:v','1','endcard.png'],root)
            with Image.open(Path(root)/'endcard.png') as image:self.assertEqual(image.size,(360,640))
