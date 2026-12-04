import copy,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from editor.local import Demo
from editor.plan import PlanError
from editor.testimonial_reel import prepare,validate_inputs,segments

class TestimonialReelTest(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
  env=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'});env.start();self.addCleanup(env.stop)
  self.demo=Demo(self.root);self.addCleanup(self.demo.pool.shutdown);self.addCleanup(self.demo.transcription_pool.shutdown)
  self.keys=[]
  for i in range(3):
   key=f'local/assets/photo-{i}.png';path=self.demo.store.path(key);path.parent.mkdir(parents=True,exist_ok=True)
   Image.new('RGB',(300,200),'blue').save(path);self.demo.state['assets'].append({'key':key,'kind':'image'});self.keys.append(key)
  self.workspace=self.demo.save_brand_profile({'profile':{'business_name':'Independent Studio','languages':['en']}})['id']
  self.inputs={'quote_1':'I said: "Keep *every* word — thank you!"','by_1':'A real customer'}
 def generate(self,n=1,ratio='16:9',**kw):return self.demo.director.generate_plan(self.workspace,'testimonial-quote',self.inputs,self.keys[:n],ratio,**kw)
 def test_verbatim_quotes_optional_attribution_and_reading_time(self):
  t=self.generate();cfg=t['testimonial_reel'];self.assertEqual(cfg['quotes'],[{'text':self.inputs['quote_1'],'by':'A real customer'}]);self.assertEqual(cfg['default_by'],'Customer')
  self.assertEqual(t['duration'],sum(s[2] for s in segments(self.inputs)));self.assertAlmostEqual(t['duration']*30,round(t['duration']*30))
  self.assertNotIn('AITraining2U',str(cfg));self.assertNotIn('default_cta',cfg['brand_profile'])
  self.inputs.update(quote_2='第二条评价，原文保留。',quote_3='Third quote; no alterations.')
  t=self.generate(2);r=prepare(t,self.demo.store,self.root/'all');self.assertEqual(len(r.quotes),3);self.assertEqual(len(r.photos),2)
  self.assertEqual(r.quotes[1]['text'],self.inputs['quote_2']);self.assertEqual(len(r.segs),5)
 def test_bad_input_rejected_before_usage(self):
  for bad in ({'quote_1':'word '*31},{'quote_1':'很'*91},{'quote_1':'x','by_2':'Invented missing author'}):
   with self.assertRaises(PlanError):validate_inputs(bad)
  with self.assertRaisesRegex(PlanError,'one photo per quote'):self.generate(2)
  self.assertFalse((self.root/'director.sqlite3').exists())
 def test_revisions_keep_quotes_and_cannot_shorten_or_translate(self):
  t=self.generate();plan=t['creative_plan']
  for change in ('Make it shorter','Translate quotes into Malay'):
   with self.assertRaises(PlanError):self.generate(previous=plan,change=change)
  changed=self.generate(previous=plan,change='Use Malay');self.assertEqual(changed['testimonial_reel']['quotes'],t['testimonial_reel']['quotes']);self.assertEqual(changed['testimonial_reel']['title'],'Kata mereka')
  self.assertEqual(changed['duration'],t['duration'])
  old=copy.deepcopy(plan);old['scenes'][-1]['out']=20
  self.assertEqual(self.generate(previous=old)['duration'],t['duration'])
 def test_safe_photos_and_completed_quote_frames(self):
  t=self.generate();r=prepare(t,self.demo.store,self.root/'render');photo=r.photo(0,1060,1080,1.4)
  self.assertEqual(photo.getpixel((500,0)),r.bg);self.assertEqual(photo.getpixel((500,540)),(0,0,255))
  frame=r.frame(r.starts[1]+r.segs[1][2]-.2)
  self.assertEqual(frame.crop((0,0,1060,1080)).tobytes(),photo.tobytes())
  self.assertEqual(r.frame(r.total-.1).size,(1920,1080))
 def test_cjk_quote_in_english_brand_keeps_spaces_and_words(self):
  from editor.timeline import fonts
  if 'cjk' not in fonts():self.skipTest('Chinese font not installed')
  self.inputs['quote_1']='I learned AI。谢谢老师！';r=prepare(self.generate(),self.demo.store,self.root/'cjk')
  rows=r.wrap(self.inputs['quote_1'],r.F['quote'],610)
  self.assertEqual(''.join(rows),self.inputs['quote_1']);self.assertEqual(r.frame(7).size,(1920,1080))
 def test_all_ratio_workflow_uses_original_score(self):
  with patch.object(self.demo.pool,'submit') as submit,patch.object(self.demo,'run') as run:
   run.side_effect=lambda job:job.update(status='ready_for_review')
   item=self.demo.content.request({'workspace_id':self.workspace,'template':'testimonial-quote','inputs':self.inputs,'asset_keys':self.keys[:1],'formats':['16:9','9:16','4:5','1:1'],'permission':True})
   task,*args=submit.call_args.args;task(*args)
  item=self.demo.state['content_items'][item['id']];self.assertEqual(item['progress'],'ready');self.assertEqual(item['music']['file'],'testimonial-score-v1')
  self.assertIn(self.inputs['quote_1'],item['captions']['caption_long']);self.assertLessEqual(len(item['captions']['caption_short']),280)
  self.assertTrue(all('testimonial_reel' in j['timeline'] and not j['timeline']['tracks']['audio'] for j in self.demo.state['jobs']))
if __name__=='__main__':unittest.main()
