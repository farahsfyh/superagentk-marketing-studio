import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from editor.local import Demo
from editor.plan import PlanError
from editor.recap_reel import recipe_config, prepare, contact_sheet


class RecapReelTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        env=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'})
        env.start();self.addCleanup(env.stop)
        self.demo=Demo(self.root)
        self.addCleanup(self.demo.pool.shutdown);self.addCleanup(self.demo.transcription_pool.shutdown)
        self.keys=[]
        for i in range(4):
            key=f'local/assets/event-{i}.png';path=self.demo.store.path(key)
            path.parent.mkdir(parents=True,exist_ok=True);Image.new('RGB',(160,240),'#1963c5').save(path)
            self.demo.state['assets'].append({'key':key,'kind':'image'})
            self.keys.append(key)
        self.workspace=self.demo.save_brand_profile({'profile':{'business_name':'Studio','languages':['en']}})['id']
        self.inputs={'event':'Community workshop','highlights':'Group exercises; Product demos','audience':'Local businesses'}

    def generate(self, **kwargs):
        return self.demo.director.generate_plan(self.workspace,'event-recap',self.inputs,self.keys,'16:9',**kwargs)

    def test_only_explicit_facts_create_quotes_and_statistics(self):
        timeline=self.generate();cfg=timeline['recap_reel']
        self.assertEqual(sum(s['beats'] for s in cfg['scenes']),60)
        self.assertFalse(any(s['type'] in ('quote','stat') for s in cfg['scenes']))
        self.assertEqual(cfg['asset_keys'],self.keys)
        for sample_claim in ('Copilot','1,500','HRDC','AITraining2U'):
            self.assertNotIn(sample_claim,str(cfg))
        inputs={**self.inputs,'highlights':'Participant said: “The exercise was useful.”','audience':'25 participants from local businesses'}
        cfg=recipe_config(timeline['creative_plan'],{},inputs)
        quote=next(s for s in cfg['scenes'] if s['type']=='quote')
        self.assertEqual(quote['quote'],'The exercise was useful.')
        self.assertEqual(quote['media'],[])
        self.assertEqual(next(s for s in cfg['scenes'] if s['type']=='stat')['number'],'25')
        inputs['audience']='Microsoft 365 users at the 2026 event'
        self.assertFalse(any(s['type']=='stat' for s in recipe_config(timeline['creative_plan'],{},inputs)['scenes']))
        inputs['audience']='Microsoft 365 participants'
        self.assertFalse(any(s['type']=='stat' for s in recipe_config(timeline['creative_plan'],{},inputs)['scenes']))

    def test_registered_video_is_supported_only_by_recap(self):
        key='local/assets/registered.mp4';self.demo.store.path(key).write_bytes(b'registered video fixture')
        self.demo.state['assets'].append({'key':key,'kind':'video','duration':4,'audio':True,'thumbnail':self.keys[0]})
        timeline=self.demo.director.generate_plan(self.workspace,'event-recap',self.inputs,[self.keys[0],key],'16:9')
        self.assertEqual(len(timeline['tracks']['video']),1)
        self.assertEqual(timeline['recap_reel']['asset_keys'],[self.keys[0],key])
        with self.assertRaises(PlanError):
            self.demo.director.generate_plan(self.workspace,'countdown',{'event':'Open day','date':'2027-12-19'},[key],'16:9')

    def test_fixed_edit_and_photo_order_are_preserved(self):
        from editor.director import validate_creative,allowed_copy
        from editor.template_recipes import load_recipes
        timeline=self.generate();plan=copy.deepcopy(timeline['creative_plan'])
        with self.assertRaisesRegex(PlanError,'fixed 30-second'):
            self.generate(previous=plan,change='Make it shorter')
        plan['scenes'][0]['asset_key'],plan['scenes'][1]['asset_key']=plan['scenes'][1]['asset_key'],plan['scenes'][0]['asset_key']
        recipe=next(r for r in load_recipes() if r['id']=='event-recap')
        options=allowed_copy(self.demo.brand_context(self.workspace),self.inputs,recipe,'en')
        with self.assertRaisesRegex(PlanError,'supplied photo order'):
            validate_creative(plan,recipe,self.keys,'en',options)

    def test_safe_montages_and_preflight_close_readers(self):
        timeline=self.generate();reel=prepare(timeline,self.demo.store,self.root/'render')
        montage=next(s for s in reel.scenes if s['type'] in ('duo','trio'))
        frame=reel.frame(montage['start']+1.8)
        self.assertNotEqual(frame.getpixel((20,1000)),(25,99,197))
        contact_sheet(reel,self.root/'stills.jpg')
        self.assertEqual(reel.clips,{})

    def test_workflow_selects_original_score_and_all_ratios(self):
        with patch.object(self.demo.pool,'submit') as submit,patch.object(self.demo,'run') as run:
            run.side_effect=lambda job:job.update(status='ready_for_review')
            item=self.demo.content.request({'workspace_id':self.workspace,'template':'event-recap',
                                            'inputs':self.inputs,'asset_keys':self.keys,'formats':['9:16','4:5','1:1','16:9'],'permission':True})
            task,*args=submit.call_args.args;task(*args)
        self.assertEqual(self.demo.state['content_items'][item['id']]['progress'],'ready')
        self.assertEqual(self.demo.state['content_items'][item['id']]['music']['file'],'recap-score-v1')
        self.assertEqual(len(self.demo.state['jobs']),4)
        self.assertTrue(all('recap_reel' in j['timeline'] and not j['timeline']['tracks']['audio'] for j in self.demo.state['jobs']))

    def test_chinese_card_and_invalid_event_name(self):
        from editor.timeline import fonts
        plan=self.generate()['creative_plan']
        translated=self.generate(previous=plan,change='Use Chinese')
        self.assertEqual(translated['recap_reel']['scenes'][0]['kicker'],'活动回顾')
        if 'cjk' in fonts():
            reel=prepare(translated,self.demo.store,self.root/'chinese')
            try:self.assertEqual(reel.frame(1.8).size,(1920,1080))
            finally:reel.close()
        with self.assertRaisesRegex(PlanError,'96 characters'):
            recipe_config(plan,{},dict(self.inputs,event='x'*97))


if __name__=='__main__':unittest.main()
