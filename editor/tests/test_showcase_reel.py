import copy,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from editor.local import Demo
from editor.plan import PlanError
from editor.showcase_reel import prepare

class ShowcaseReelTest(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
  env=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'});env.start();self.addCleanup(env.stop)
  self.demo=Demo(self.root);self.addCleanup(self.demo.pool.shutdown);self.addCleanup(self.demo.transcription_pool.shutdown)
  self.keys=[]
  for i in range(12):
   key=f'local/assets/photo-{i}.png';path=self.demo.store.path(key);path.parent.mkdir(parents=True,exist_ok=True)
   image=Image.new('RGB',(300,200),'blue');image.putpixel((0,0),(255,0,0));image.save(path)
   self.demo.state['assets'].append({'key':key,'kind':'image'});self.keys.append(key)
  self.workspace=self.demo.save_brand_profile({'profile':{'business_name':'Independent Studio','languages':['en']}})['id']
 def generate(self,n=3,ratio='16:9',**kw):return self.demo.director.generate_plan(self.workspace,'showcase-tour',{},self.keys[:n],ratio,**kw)
 def test_all_counts_order_and_pacing(self):
  for n in range(3,13):
   t=self.generate(n);cfg=t['showcase_reel'];self.assertEqual([p['asset_key'] for p in cfg['photos']],self.keys[:n]);self.assertEqual(t['duration'],n*(4 if n>=10 else 5))
   self.assertNotIn('detailing',str(cfg));self.assertEqual(cfg['brand_profile']['default_cta'],'');self.assertEqual(cfg['brand_profile']['contact'],{})
  with self.assertRaises(PlanError):self.generate(2)
 def test_revisions_upgrade_old_plans_and_shorter(self):
  old=copy.deepcopy(self.generate()['creative_plan'])
  for i,s in enumerate(old['scenes']):s['in'],s['out']=i*20,(i+1)*20
  self.assertEqual(self.generate(previous=old)['duration'],15)
  self.assertEqual(self.generate(previous=old,change='Make it shorter')['duration'],12)
 def test_full_photo_and_midglide(self):
  t=self.generate();reel=prepare(t,self.demo.store,self.root/'render')
  card=reel.card(0,3,640,960);self.assertEqual(card.getpixel((320,0)),reel.bgc)
  self.assertEqual(card.getpixel((320,480)),(0,0,255))
  self.assertEqual(reel.pos(5),0);self.assertAlmostEqual(reel.pos(5.375),.5)
  for at in (1,5.375,11,14.9):self.assertEqual(reel.frame(at).size,(1920,1080))
 def test_actual_cta_contacts_and_cjk(self):
  kit=self.demo.state['brand_kits'][self.workspace];kit['profile'].update(default_cta='Book *123# now',contact={'website':'example.com','phone':'+60123456789'})
  t=self.generate();self.assertEqual(t['showcase_reel']['photos'][-1]['text'],'Book *123# now')
  r=prepare(t,self.demo.store,self.root/'contact');self.assertEqual(r.frame(14).size,(1920,1080))
  from editor.timeline import fonts
  if 'cjk' in fonts():
   zh=self.generate(previous=t['creative_plan'],change='Use Chinese');self.assertEqual(prepare(zh,self.demo.store,self.root/'zh').frame(8).size,(1920,1080))
 def test_workflow_all_ratios_and_original_score(self):
  with patch.object(self.demo.pool,'submit') as submit,patch.object(self.demo,'run') as run:
   run.side_effect=lambda job:job.update(status='ready_for_review')
   item=self.demo.content.request({'workspace_id':self.workspace,'template':'showcase-tour','inputs':{},'asset_keys':self.keys[:3],'formats':['16:9','9:16','4:5','1:1'],'permission':True})
   task,*args=submit.call_args.args;task(*args)
  item=self.demo.state['content_items'][item['id']];self.assertEqual(item['progress'],'ready');self.assertEqual(item['music']['file'],'showcase-score-v1')
  self.assertTrue(all('showcase_reel' in j['timeline'] and not j['timeline']['tracks']['audio'] for j in self.demo.state['jobs']))
if __name__=='__main__':unittest.main()
