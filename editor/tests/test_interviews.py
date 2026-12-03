import copy
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from editor.timeline import compile_timeline
from editor.interviews import parse_captions
from editor.plan import PlanError
from editor.local import LocalStore, Demo
from editor.timeline_render import render_timeline
from editor.tests.test_engine import executable


def fixture():
    assets=[{'key':f'local/{i}.mp4','kind':'video','duration':4,'audio':True} for i in range(2)]
    answers=[{'id':str(i),'key':assets[i%2]['key'],'question':q,'in':.3,'out':2.8,
              'transcript':'We enjoyed working together','role':f'Customer {i%2+1}',
              'name':'Sam' if i==0 else '', 'name_confirmed':i==0,'reviewed':True,
              'captions':'0 | 1 | We enjoyed\n1 | 2.5 | working together | together'}
             for i,q in enumerate(['q2','q1','q1'])]
    draft={'id':'interview-test','template':'testimonial-clean','mode':'interview','duration':60,
           'media':[{'key':a['key']} for a in assets], 'font':'clean','palette':'paper',
           'title':'Customer voices','cta':'Learn more','brand':{'name':'Example Co','website':'example.com'},
           'interview':{'questions':[{'id':'q1','text':'What stood out?'},{'id':'q2','text':'How was it?'}],
                        'answers':answers,'show_names':True}}
    return draft,assets


class InterviewTests(unittest.TestCase):
    def test_question_order_consistent_roles_and_no_brand_invention(self):
        d,a=fixture();original=copy.deepcopy(d)
        t=compile_timeline(d,a)
        self.assertEqual([v['id'] for v in t['tracks']['video']],['1','2','0'])
        self.assertEqual(t['attribution'],'roles-only')
        self.assertNotIn('Sam',t['social_caption'])
        self.assertNotIn('AITraining2U',t['social_caption'])
        self.assertEqual(d,original)
        self.assertFalse(t['verification']['automatic_asr'])
        self.assertFalse(t['verification']['render_retranscription'])
        first=t['tracks']['video'][0]
        self.assertAlmostEqual(first['in'],.22)
        captions=[v for v in t['tracks']['text'] if v['position']=='caption']
        self.assertAlmostEqual(captions[0]['start'],first['start']+.08)
        self.assertTrue(t['captions_srt'].startswith('1\n'))
        self.assertEqual(len(t['tracks']['image']),2)

    def test_export_requires_review_audio_and_multiple_sources(self):
        for change in ('review','audio','single'):
            d,a=fixture()
            if change=='review':d['interview']['answers'][0]['reviewed']=False
            if change=='audio':a[0]['audio']=False
            if change=='single':
                for answer in d['interview']['answers']:answer['key']=a[0]['key']
            with self.subTest(change=change),self.assertRaises(PlanError):compile_timeline(d,a)

    def test_caption_validation(self):
        for value in ('0 | 1 | invented words','0 | 2 | We enjoyed\n1 | 2.5 | working together',
                      '0 | 5 | We enjoyed','0 | 1 | We enjoyed | missing'):
            with self.subTest(value=value),self.assertRaises(PlanError):
                parse_captions(value,'We enjoyed working together',2.5)

    def test_client_kits_persist_separately(self):
        d,a=fixture()
        with tempfile.TemporaryDirectory() as root:
            demo=Demo(root);demo.state['assets']=a
            one=demo.save_brand_kit({'name':'First client','draft':d})
            d['brand']={'name':'Other client','website':'other.example'}
            two=demo.save_brand_kit({'name':'Other client','draft':d})
            self.assertEqual(one['brand']['name'],'Example Co')
            self.assertNotEqual(one['id'],two['id'])
            demo.pool.shutdown();reopened=Demo(root)
            self.assertEqual(len(reopened.state['brand_kits']),2)
            reopened.pool.shutdown()


@unittest.skipUnless(executable('ffmpeg') and executable('ffprobe'),'Install FFmpeg')
class InterviewMediaTests(unittest.TestCase):
    def test_cards_concat_captions_and_measured_audio_render(self):
        d,a=fixture()
        with tempfile.TemporaryDirectory() as root:
            store=LocalStore(root);store.path('local').mkdir()
            for i in range(2):
                subprocess.run([executable('ffmpeg'),'-v','error','-y','-f','lavfi','-i',f'color=c={"blue" if i else "green"}:s=320x180:r=30',
                                '-f','lavfi','-i',f'sine=frequency={440+i*100}:sample_rate=48000','-t','4',
                                '-c:v','libx264','-c:a','aac',str(store.path(a[i]['key']))],check=True)
            timeline=compile_timeline(d,a)
            result=render_timeline(timeline,store,Path(root)/'render','preview')
            self.assertTrue(result['path'].is_file())
            self.assertAlmostEqual(result['duration'],timeline['duration'],delta=.12)
            self.assertEqual((result['width'],result['height']),(360,640))
            self.assertFalse(result['verification']['render_retranscription'])
            self.assertIn('together',result['captions_srt'])
            self.assertTrue((Path(root)/'render'/'concat.txt').is_file())
