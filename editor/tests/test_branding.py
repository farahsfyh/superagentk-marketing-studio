import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
from editor.branding import transparent_logo, prepare_logo
from editor.local import LocalStore
from editor.render import checksum
from editor.timeline import compile_timeline, PALETTES
from editor.timeline_render import render_timeline
from editor.tests.test_engine import executable
from editor.tests.test_timeline import draft, assets
from editor.plan import PlanError


def logo_fixture(path):
    image=Image.new('RGB',(100,100),'white');draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((5,5,94,94),radius=22,fill=(220,40,70))
    draw.ellipse((35,35,65,65),fill='white');image.save(path)


class BrandingTests(unittest.TestCase):
    def test_outer_background_removed_and_inner_white_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            source=Path(root)/'logo.png';result=Path(root)/'transparent.png';logo_fixture(source)
            before=checksum(source)
            self.assertEqual(transparent_logo(source,result),'removed')
            self.assertEqual(checksum(source),before)
            with Image.open(result) as image:
                self.assertEqual(image.getpixel((0,0))[3],0)
                self.assertEqual(image.getpixel((image.width//2,image.height//2)),(255,255,255,255))

    def test_already_transparent_and_full_bleed_marks_are_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            source=Path(root)/'logo.png';result=Path(root)/'result.png'
            Image.new('RGB',(20,20),'blue').save(source)
            self.assertEqual(transparent_logo(source,result),'kept-original')
            with Image.open(result) as image:self.assertEqual(image.getchannel('A').getextrema(),(255,255))
            image=Image.new('RGBA',(20,20));ImageDraw.Draw(image).rectangle((4,4,15,15),fill='white');image.save(source)
            self.assertEqual(transparent_logo(source,result),'already-transparent')
            with Image.open(result) as image:self.assertEqual(image.getpixel((5,5)),(255,255,255,255))

    def test_style_values_are_validated_and_palette_does_not_mutate(self):
        p=draft();original=PALETTES[0].copy()
        p.update(custom_palette={'background':'#113322','text':'#ffffff','accent':'#eedd55'},font_scale=1.2,font_weight=700,text_preset='outline')
        timeline=compile_timeline(p,assets())
        self.assertEqual(timeline['style']['palette']['background'],'#113322')
        self.assertEqual(PALETTES[0],original)
        for field,value in [('font_scale',5),('font_weight',999),('text_preset','invalid'),('logo_size',2),('logo_opacity',0),('logo_corner','middle'),('text_shadow','yes')]:
            p=draft();p[field]=value
            with self.assertRaises(PlanError):compile_timeline(p,assets())


@unittest.skipUnless(executable('ffmpeg') and executable('ffprobe'),'Install FFmpeg and FFprobe.')
class StyledMediaTests(unittest.TestCase):
    def test_all_text_presets_export_and_logo_background_is_transparent(self):
        with tempfile.TemporaryDirectory() as root:
            store=LocalStore(root);store.path('local').mkdir()
            Image.new('RGB',(400,600),(40,120,70)).save(store.path('local/photo.jpg'))
            logo_fixture(store.path('local/logo.png'))
            metadata=prepare_logo(store,'local/logo.png')
            media=assets()+[{'key':'local/logo.png','kind':'logo',**metadata}]
            p=draft();p.update(media=[{'key':'local/photo.jpg','caption':'Caption sample'}],logo='local/logo.png',font_weight=700,font_scale=1.1)
            for preset in ('label','clean','outline','lower-third'):
                p['text_preset']=preset
                timeline=compile_timeline(p,media)
                self.assertEqual(timeline['style']['logo'],metadata['transparent_key'])
                result=render_timeline(timeline,store,Path(root)/preset,'preview')
                self.assertAlmostEqual(result['duration'],5,delta=.1)
                with Image.open(result['thumbnail']) as image:
                    r,g,b=image.getpixel((285,28))
                    self.assertGreater(g,r)
                    self.assertGreater(sum(image.getpixel((311,54))),650)
