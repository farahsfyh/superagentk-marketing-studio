"""Streamlit Community Cloud review wrapper for the existing studio interface."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
from urllib.request import urlopen
import zipfile

import streamlit as st
from streamlit.components.v1 import declare_component

ROOT=Path(__file__).resolve().parents[1]

@st.cache_resource(show_spinner=False)
def preview_files():
    manifest=ROOT/'demo-previews.json'
    if not manifest.is_file():return None
    config=json.loads(manifest.read_text(encoding='utf-8'))
    root=Path(tempfile.gettempdir())/('brand-video-previews-'+config['sha256'][:16])
    if (root/'ready').is_file():return root
    root.mkdir(parents=True,exist_ok=True)
    with urlopen(config['url'],timeout=60) as response:payload=response.read(50*1024*1024+1)
    if len(payload)>50*1024*1024 or hashlib.sha256(payload).hexdigest()!=config['sha256']:raise ValueError('Preview package could not be verified.')
    archive=root/'previews.zip';archive.write_bytes(payload)
    allowed={name+ext for name in config['templates'] for ext in ('.mp4','.jpg')}
    with zipfile.ZipFile(archive) as source:
        if set(source.namelist())!=allowed or sum(i.file_size for i in source.infolist())>100*1024*1024:raise ValueError('Invalid preview package.')
        for name in allowed:(root/name).write_bytes(source.read(name))
    (root/'ready').touch()
    return root

@st.cache_resource(show_spinner=False,max_entries=8)
def get_session(token):
    from .review_host import ReviewSession
    return ReviewSession(Path(tempfile.mkdtemp(prefix='brand-video-review-')),preview_files())

def main():
    st.set_page_config(page_title='Brand Video Studio',layout='wide',initial_sidebar_state='collapsed')
    # This hosted preview never reads production account credentials or publisher configuration.
    for purpose in ('TEXT','VISION','TTS'):os.environ['AUTOPILOT_'+purpose+'_PROVIDER']='mock'
    os.environ.pop('EDITOR_PUBLISHER_CONFIG',None)
    st.markdown('''<style>
      header[data-testid="stHeader"]{display:none}
      [data-testid="stMain"]{overflow:hidden}
      .block-container{max-width:none;padding:0!important;height:100dvh}
      .block-container>[data-testid="stVerticalBlock"]{height:100%;gap:0}
      .st-key-studio{flex:1;min-height:0}
      .st-key-studio>div{height:100%}
      .st-key-studio iframe{height:100%!important;display:block}
    </style>''',unsafe_allow_html=True)
    st.caption('Review preview · Publishing is simulated. Uploaded files are temporary.')
    token=st.session_state.setdefault('review_token',secrets.token_urlsafe(24))
    with st.spinner('Preparing Brand Video Studio…'):
        session=get_session(token)
    from streamlit.runtime import get_instance
    manager=get_instance().media_file_mgr
    def publish(data,kind,key,name):return manager.add(data,kind,token+'/'+key,file_name=name)
    media,font_urls=session.media(publish)
    response=st.session_state.get('review_response')
    if response:
        def rewrite(value):
            if isinstance(value,str) and value.startswith('/media/'):return media.get(value[7:],'')
            if isinstance(value,dict):return {k:rewrite(v) for k,v in value.items()}
            if isinstance(value,list):return [rewrite(v) for v in value]
            return value
        response={**response,'body':rewrite(response['body'])}
    studio=declare_component('brand_video_studio',path=str(ROOT/'editor/local_ui'))
    request=studio(media=media,fonts=font_urls,response=response,key='studio',default=None)
    if isinstance(request,dict) and request.get('id')!=st.session_state.get('review_request_id'):
        st.session_state.review_response=session.request(request)
        st.session_state.review_request_id=request.get('id')
        st.rerun()
