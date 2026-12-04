import base64,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from editor.review_host import ReviewSession

class ReviewHostTests(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
  self.root=Path(temp.name)
  config=patch.dict(os.environ,{'AUTOPILOT_TEXT_PROVIDER':'mock','AUTOPILOT_VISION_PROVIDER':'mock'});config.start();self.addCleanup(config.stop)
  self.session=ReviewSession(self.root/'one');self.addCleanup(self.session.close)
 def request(self,path,body=None,id='test'):
  return self.session.request({'id':id,'method':'POST' if body is not None else 'GET','path':path,'body':base64.b64encode(json.dumps(body).encode()).decode() if body is not None else None,'headers':{'Content-Type':'application/json'}})
 def test_existing_interface_api_and_duplicate_request(self):
  self.assertEqual(self.request('/api/catalog')['status'],200)
  body={'profile':{'business_name':'Review company','languages':['en']}}
  first=self.request('/api/brand-profiles',body,'write-one');second=self.request('/api/brand-profiles',body,'write-one')
  self.assertEqual(first,second);self.assertEqual(len(self.session.demo.state['brand_kits']),2)
 def test_rejects_external_urls_traversal_and_bad_bodies(self):
  for path in ('https://example.com/api/state','/api/../private','/api/%2e%2e/private','/state'):
   self.assertEqual(self.request(path,id=path)['status'],400)
  self.assertEqual(self.session.request({'id':'bad','path':'/api/state','body':'!invalid!','method':'POST'})['status'],400)
 def test_sessions_and_exported_files_are_isolated(self):
  other=ReviewSession(self.root/'two');self.addCleanup(other.close)
  self.request('/api/brand-profiles',{'profile':{'business_name':'Only session one','languages':['en']}},'profile')
  self.assertEqual(len(other.demo.state['brand_kits']),1)
  seen=[]
  media,fonts=self.session.media(lambda data,kind,key,name:seen.append(key) or '/media/demo')
  self.assertFalse(media);self.assertTrue(fonts)
  self.assertFalse(any('state.json' in key or 'sqlite' in key for key in seen))
  self.assertFalse(self.session.demo.post_queue.config)
if __name__=='__main__':unittest.main()
