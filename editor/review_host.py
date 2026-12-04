"""Isolated, Mock-only transport for the hosted review shell."""
import base64
import json
import mimetypes
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from .local import Demo,handler
from .timeline import fonts

_RENDER_LOCK=threading.Lock()
LIMIT=20*1024*1024

class ReviewDemo(Demo):
    def run(self,job):
        with _RENDER_LOCK:
            return super().run(job)

class ReviewSession:
    def __init__(self,root,previews=None):
        self.demo=ReviewDemo(root)
        self.demo.post_queue.config={}
        self.demo.save_brand_profile({'profile':{'business_name':'Demo brand','languages':['en']}})
        if previews:self.demo.install_template_previews(previews)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),handler(self.demo))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.demo.post_queue.start();self.demo.campaigns.start()
        self.last_response=None
        self.file_cache={}

    def request(self,request):
        identifier=request.get('id')
        if self.last_response and self.last_response['id']==identifier:return self.last_response
        path=request.get('path','');method=request.get('method','GET')
        if not isinstance(path,str) or len(path)>2048:return {'id':identifier,'status':400,'body':{'error':'Invalid preview request.'}}
        route=urlsplit(path)
        if (not isinstance(identifier,str) or len(identifier)>100 or method not in ('GET','POST')
                or route.scheme or route.netloc or not route.path.startswith('/api/')
                or '..' in unquote(route.path).split('/') or route.fragment):
            return {'id':identifier,'status':400,'body':{'error':'Invalid preview request.'}}
        try:
            encoded=request.get('body')
            if encoded is not None and (not isinstance(encoded,str) or len(encoded)>LIMIT*4//3+8):raise ValueError('For this review preview, upload files below 20 MB.')
            body=base64.b64decode(encoded,validate=True) if encoded is not None else None
            if body is not None and len(body)>LIMIT:raise ValueError('For this review preview, upload files below 20 MB.')
            headers={'X-Editor-Request':'1','Content-Type':request.get('headers',{}).get('Content-Type','application/json')}
            target=f'http://127.0.0.1:{self.server.server_port}'+path
            try:
                response=urlopen(Request(target,data=body,method=method,headers=headers),timeout=60)
            except HTTPError as error:response=error
            with response:
                result={'id':identifier,'status':response.code,'body':json.loads(response.read())}
        except (OSError,ValueError) as error:
            result={'id':identifier,'status':400,'body':{'error':str(error) if isinstance(error,ValueError) else 'The preview could not complete this request. Try again.'}}
        self.last_response=result
        return result

    def media(self,publish):
        with self.demo.lock:
            keys={a[field] for a in self.demo.state['assets'] for field in ('key','proxy','thumbnail','transparent_key') if a.get(field)}
            for job in self.demo.state['jobs']:
                keys.update(job.get('result',{}).get(k,'') for k in ('video_key','thumbnail_key'))
            for entry in self.demo.state.get('template_previews',{}).values():keys.update(entry.values())
        def add(path,key):
            path=Path(path);stamp=(str(path),path.stat().st_size,path.stat().st_mtime_ns)
            if stamp not in self.file_cache:self.file_cache[stamp]=path.read_bytes()
            kind=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            return publish(self.file_cache[stamp],kind,key,path.name)
        media={key:add(self.demo.store.path(key),'media/'+key) for key in keys if key and self.demo.store.path(key).is_file()}
        font_urls={key:add(item['path'],'font/'+key) for key,item in fonts().items()}
        return media,font_urls

    def close(self):
        if not getattr(self,'server',None):return
        self.server.shutdown();self.server.server_close();self.server=None
        self.demo.campaigns.close();self.demo.post_queue.close()
        self.demo.pool.shutdown(wait=False,cancel_futures=True)
        self.demo.transcription_pool.shutdown(wait=False,cancel_futures=True)

    def __del__(self):
        self.close()
