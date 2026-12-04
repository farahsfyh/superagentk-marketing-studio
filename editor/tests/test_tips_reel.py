import copy,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from editor.local import Demo
from editor.plan import PlanError
from editor.tips_reel import prepare,default_copy,generate_copy
from providers.llm import Mock

class TipsReelTest(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
  env=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'});env.start();self.addCleanup(env.stop)
  self.demo=Demo(self.root);self.addCleanup(self.demo.pool.shutdown);self.addCleanup(self.demo.transcription_pool.shutdown)
  self.keys=[]
  for i in range(4):
   key=f'local/assets/photo-{i}.png';p=self.demo.store.path(key);p.parent.mkdir(parents=True,exist_ok=True)
   Image.new('RGB',(300,200),'blue').save(p);self.demo.state['assets'].append({'key':key,'kind':'image'});self.keys.append(key)
  self.workspace=self.demo.save_brand_profile({'profile':{'business_name':'Independent Studio','languages':['en']}})['id']
  self.inputs={'topic':'Preparing useful meeting notes'}
 def generate(self,n=4,ratio='16:9',**kw):return self.demo.director.generate_plan(self.workspace,'tips-explainer',self.inputs,self.keys[:n],ratio,**kw)
 def test_photo_mapping_and_fixed_edit(self):
  for n,slots in {1:[0,0,0,0],2:[0,1,0,1],3:[0,1,2,0],4:[0,1,2,3]}.items():
   t=self.generate(n);cfg=t['tips_reel'];self.assertEqual(t['duration'],25);self.assertEqual(cfg['asset_keys'],self.keys[:n]);self.assertEqual(prepare(t,self.demo.store,self.root/str(n)).slot,slots)
   self.assertTrue(all(not tip['arrow'] for tip in cfg['tips']));self.assertNotIn('chicken',str(cfg).lower())
 def test_exact_custom_tips_and_revisions(self):
  self.inputs['tip_1']='Keep *literal* input codes'
  t=self.generate();self.assertEqual(t['tips_reel']['tips'][0]['headline'],self.inputs['tip_1']);self.assertTrue(t['tips_reel']['plain_copy'])
  with self.assertRaisesRegex(PlanError,'fixed 25-second'):self.generate(previous=t['creative_plan'],change='Make it shorter')
  old=copy.deepcopy(t['creative_plan'])
  for i,s in enumerate(old['scenes']):s['in'],s['out']=i*3,(i+1)*3
  self.assertEqual(self.generate(previous=old)['duration'],25)
 def test_invalid_copy_falls_back_and_ledger_records_it(self):
  original=Mock.generate_json
  def respond(adapter,system,user,schema,images=None,*,usage=None):
   value=original(adapter,system,user,schema,images,usage=usage)
   if schema['title']=='three_tips_copy':value['notes'][0]='Guaranteed 9999% results'
   return value
  with patch.object(Mock,'generate_json',respond):t=self.generate()
  self.assertNotIn('9999',str(t['tips_reel']));self.assertEqual(t['tips_reel']['creative'],default_copy(self.inputs,'en'))
  import sqlite3
  with sqlite3.connect(self.root/'director.sqlite3') as c:self.assertTrue(c.execute("SELECT 1 FROM usage WHERE status='invalid_output'").fetchone())
 def test_full_photo_fit_complete_frames_and_cjk(self):
  r=prepare(self.generate(),self.demo.store,self.root/'render');photo=r.photo(0,1.4)
  self.assertEqual(photo.getpixel((400,0)),r.bg);self.assertEqual(photo.getpixel((400,400)),(0,0,255))
  for at in (2.8,7.8,13.8,19.8,24.8):self.assertEqual(r.frame(at).size,(1920,1080))
  from editor.timeline import fonts
  if 'cjk' in fonts():
   t=self.generate(previous=self.generate()['creative_plan'],change='Use Chinese');r=prepare(t,self.demo.store,self.root/'zh');self.assertEqual(r.frame(19.8).size,(1920,1080));self.assertEqual(t['tips_reel']['tip_label'],'技巧');self.assertEqual(''.join(w for w,_ in r.words('Keep this English phrase')), 'Keep this English phrase')
 def test_invalid_input_before_usage(self):
  self.inputs['tip_1']='one two three four five six seven'
  with self.assertRaises(PlanError):self.generate()
  self.assertFalse((self.root/'director.sqlite3').exists())
 def test_workflow_shares_copy_across_ratios_and_caption_rewrite(self):
  with patch.object(self.demo.pool,'submit') as submit,patch.object(self.demo,'run') as run:
   run.side_effect=lambda job:job.update(status='ready_for_review')
   item=self.demo.content.request({'workspace_id':self.workspace,'template':'tips-explainer','inputs':self.inputs,'asset_keys':self.keys,'formats':['16:9','9:16','4:5','1:1'],'permission':True})
   task,*args=submit.call_args.args;task(*args)
  item=self.demo.state['content_items'][item['id']];self.assertEqual(item['progress'],'ready',item.get('error'));self.assertEqual(item['music']['file'],'tips-score-v1')
  jobs=self.demo.state['jobs'];self.assertTrue(all(j['timeline']['tips_reel']==jobs[0]['timeline']['tips_reel'] for j in jobs))
  for tip in jobs[0]['timeline']['tips_reel']['tips']:self.assertIn(tip['headline'],item['captions']['caption_long'])
  rewritten=self.demo.content.rewrite_caption({'id':item['id']});self.assertIn('Review what worked',rewritten['captions']['caption_long']);self.assertLessEqual(len(rewritten['captions']['caption_short']),280)
if __name__=='__main__':unittest.main()
