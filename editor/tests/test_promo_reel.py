import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from editor.local import Demo
from editor.plan import PlanError
from editor.promo_reel import amount_from_offer,prepare,validate_inputs


class PromoReelTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        env=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'})
        env.start();self.addCleanup(env.stop)
        self.demo=Demo(self.root);self.addCleanup(self.demo.pool.shutdown);self.addCleanup(self.demo.transcription_pool.shutdown)
        self.keys=[]
        for i in range(4):
            key=f'local/assets/promo-{i}.png';path=self.demo.store.path(key);path.parent.mkdir(parents=True,exist_ok=True)
            Image.new('RGB',(240,320),'#1963c5').save(path);self.demo.state['assets'].append({'key':key,'kind':'image'});self.keys.append(key)
        self.workspace=self.demo.save_brand_profile({'profile':{'business_name':'Independent Studio','languages':['en']}})['id']
        self.inputs={'offer':'20% off selected drinks; one offer per customer.','date':'2026-12-19',
                     'cta':'Visit the outlet; Mention SAVE20 at checkout'}

    def generate(self,count=4,ratio='16:9',**options):
        return self.demo.director.generate_plan(self.workspace,'promo-offer',self.inputs,self.keys[:count],ratio,**options)

    def test_exact_terms_date_and_all_photo_counts(self):
        slots={1:[0,0,0,0],2:[0,1,0,1],3:[0,1,2,2],4:[0,1,2,3]}
        for count in range(1,5):
            timeline=self.generate(count);cfg=timeline['promo_reel']
            self.assertEqual(timeline['duration'],15.5)
            self.assertEqual(cfg['offer']['condition'],self.inputs['offer'])
            self.assertEqual(cfg['offer']['amount'],'20%')
            self.assertEqual(cfg['date']['chips'],['SAT 19 DEC'])
            self.assertEqual(cfg['claim']['steps'],['Visit the outlet','Mention SAVE20 at checkout'])
            self.assertEqual(prepare(timeline,self.demo.store,self.root/str(count)).slots,slots[count])
            for claim in ('RM5,000','SHOW UNIT','selected three-bedroom'):
                self.assertNotIn(claim,str(cfg))

    def test_amounts_are_not_inferred_from_product_numbers_or_negation(self):
        for offer in ('Visit a 3-bedroom show unit','No RM50 discount','Not free','RM10 deposit for RM50 voucher'):
            self.assertEqual(amount_from_offer(offer,'Offer'),'Offer')
        self.assertEqual(amount_from_offer('Get a RM5,000 voucher','Offer'),'RM5,000')
        self.assertEqual(amount_from_offer('Up to 20% off selected items','Offer'),'Up to 20%')
        self.assertEqual(amount_from_offer('FREE drink with your order','Offer'),'FREE')

    def test_fixed_revisions_and_source_order(self):
        from editor.director import validate_creative,allowed_copy
        from editor.template_recipes import load_recipes
        plan=self.generate()['creative_plan']
        with self.assertRaisesRegex(PlanError,'fixed 15.5-second'):self.generate(previous=plan,change='Make it shorter')
        old=copy.deepcopy(plan)
        for i,scene in enumerate(old['scenes']):scene['in'],scene['out']=i*3,(i+1)*3
        self.assertEqual(self.generate(previous=old)['duration'],15.5)
        plan['scenes'][0]['asset_key'],plan['scenes'][1]['asset_key']=plan['scenes'][1]['asset_key'],plan['scenes'][0]['asset_key']
        recipe=next(r for r in load_recipes() if r['id']=='promo-offer')
        options=allowed_copy(self.demo.brand_context(self.workspace),self.inputs,recipe,'en')
        with self.assertRaisesRegex(PlanError,'supplied photo order'):validate_creative(plan,recipe,self.keys,'en',options)

    def test_claim_codes_keep_literal_asterisks_and_validation(self):
        self.inputs['cta']='Dial *123# to claim'
        cfg=self.generate()['promo_reel']
        self.assertEqual(cfg['claim']['steps'],['Dial *123# to claim'])
        self.assertTrue(cfg['plain_copy'])
        with self.assertRaises(PlanError):validate_inputs(dict(self.inputs,offer='x'*181),'en')
        with self.assertRaises(PlanError):validate_inputs(dict(self.inputs,cta='a;b;c;d'),'en')
        with self.assertRaises(PlanError):validate_inputs(dict(self.inputs,date='2027-02-30'),'en')

    def test_localised_dates_cjk_and_photo_protection(self):
        timeline=self.generate();reel=prepare(timeline,self.demo.store,self.root/'safe')
        before=reel.bgimg.copy();reel.photos(before,5.2)
        frame=reel.frame(5.2)
        self.assertEqual(frame.crop((860,0,1920,1080)).tobytes(),before.crop((860,0,1920,1080)).tobytes())
        plan=timeline['creative_plan']
        for request,weekday in (('Use Malay','SAB'),('Use Chinese','周六')):
            translated=self.generate(previous=plan,change=request)
            self.assertTrue(translated['promo_reel']['date']['chips'][0].startswith(weekday))
            if 'Chinese' in request:
                from editor.timeline import fonts
                if 'cjk' in fonts():self.assertEqual(prepare(translated,self.demo.store,self.root/'cjk').frame(15.2).size,(1920,1080))

    def test_workflow_routes_all_ratios_to_skill_and_original_music(self):
        with patch.object(self.demo.pool,'submit') as submit,patch.object(self.demo,'run') as run:
            run.side_effect=lambda job:job.update(status='ready_for_review')
            item=self.demo.content.request({'workspace_id':self.workspace,'template':'promo-offer','inputs':self.inputs,
                                            'asset_keys':self.keys,'formats':['16:9','9:16','4:5','1:1'],'permission':True})
            task,*args=submit.call_args.args;task(*args)
        self.assertEqual(self.demo.state['content_items'][item['id']]['progress'],'ready')
        self.assertEqual(self.demo.state['content_items'][item['id']]['music']['file'],'promo-score-v1')
        self.assertEqual(len(self.demo.state['jobs']),4)
        self.assertTrue(all('promo_reel' in j['timeline'] and not j['timeline']['tracks']['audio'] for j in self.demo.state['jobs']))


if __name__=='__main__':unittest.main()
