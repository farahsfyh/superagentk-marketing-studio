import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch, MagicMock

from editor.local import Demo
from editor.plan import PlanError
from editor.interviews import parse_captions
from editor.transcription import LANGUAGES, timed_cues, transcribe_audio
from editor.timeline import compile_timeline


class TranscriptionTests(unittest.TestCase):
    def test_languages_and_local_word_timing_adapter(self):
        words=[NS(start=i*.4,end=i*.4+.3,word=w) for i,w in enumerate(['We','enjoy','working','together.'])]
        for language in LANGUAGES:
            with self.subTest(language=language),patch.dict('sys.modules',{'faster_whisper':NS(WhisperModel=MagicMock())}),patch('editor.transcription._model') as model:
                model.transcribe.return_value=(iter([NS(words=words)]),NS(language=language))
                result=transcribe_audio('sample.wav',language,2)
                options=model.transcribe.call_args.kwargs
                self.assertEqual(options['language'],language)
                self.assertEqual(options['task'],'transcribe')
                self.assertTrue(options['word_timestamps'])
                self.assertFalse(result['reviewed'])
                self.assertEqual(result['cues'][0]['start'],0)
                self.assertEqual(result['cues'][0]['end'],1.5)

    def test_chinese_cues_validate_without_invented_spaces_or_words(self):
        words=[NS(start=i*.3,end=i*.3+.25,word=w) for i,w in enumerate(['我们','喜欢','一起','工作。'])]
        cues=timed_cues([NS(words=words)],2)
        text=''.join(c['text'] for c in cues)
        rows='\n'.join(f"{c['start']} | {c['end']} | {c['text']}" for c in cues)
        self.assertEqual(text,'我们喜欢一起工作。')
        self.assertEqual(len(parse_captions(rows,text,2)),len(cues))
        with self.assertRaises(PlanError):parse_captions('0 | 1 | 我们购买汽车',text,2)

    def test_missing_word_timestamps_and_no_speech_do_not_fabricate_captions(self):
        self.assertEqual(timed_cues([NS(words=None,text='no timing')],2),[])
        with patch.dict('sys.modules',{'faster_whisper':NS(WhisperModel=MagicMock())}),patch('editor.transcription._model') as model:
            model.transcribe.return_value=(iter([]),NS(language='en'))
            with self.assertRaisesRegex(ValueError,'No clear speech'):transcribe_audio('silent.wav','en',2)

    def test_job_validation_deduplication_persistence_and_restart(self):
        with tempfile.TemporaryDirectory() as root:
            demo=Demo(root)
            demo.state['assets']=[{'key':'local/video.mp4','kind':'video','audio':True,'duration':10,'thumbnail':'local/thumb.jpg'}]
            with patch.object(demo.transcription_pool,'submit'):
                task=demo.start_transcription({'key':'local/video.mp4','language':'ms','in':1,'out':5})
                self.assertEqual(demo.start_transcription({'key':'local/video.mp4','language':'ms','in':1,'out':5})['id'],task['id'])
                self.assertEqual(len(demo.state['transcriptions']),1)
                for values in ({'language':'xx'}, {'key':'local/private.mp4'}, {'in':-1}, {'out':11}, {'in':float('nan')}):
                    with self.subTest(values=values),self.assertRaises(PlanError):
                        demo.start_transcription({'key':'local/video.mp4','language':'en','in':0,'out':5,**values})
            demo.pool.shutdown();demo.transcription_pool.shutdown()
            reopened=Demo(root)
            self.assertEqual(reopened.state['transcriptions'][task['id']]['status'],'failed')
            reopened.pool.shutdown();reopened.transcription_pool.shutdown()

    def test_job_extracts_original_selected_audio_and_preserves_errors_safely(self):
        with tempfile.TemporaryDirectory() as root:
            demo=Demo(root)
            task={'id':'one','key':'local/video.mp4','language':'zh','in':2,'out':4,'status':'queued'}
            demo.state['transcriptions']['one']=task
            with patch('editor.local.ffmpeg') as extract,patch('editor.local.transcribe_audio',return_value={'text':'测试','cues':[]}) as recognise:
                demo.run_transcription(task)
                self.assertEqual(task['status'],'ready')
                self.assertIn(str(demo.store.path('local/video.mp4')),extract.call_args.args[0])
                self.assertEqual(recognise.call_args.args[1:3],('zh',2))
            with patch('editor.local.ffmpeg',side_effect=RuntimeError('private-secret-path')):
                demo.run_transcription(task)
                self.assertEqual(task['status'],'failed')
                self.assertNotIn('private-secret',task['error'])
            demo.pool.shutdown();demo.transcription_pool.shutdown()

    def test_corrected_text_and_times_drive_template_export_and_require_review(self):
        assets=[{'key':'local/video.mp4','kind':'video','duration':10,'audio':True}]
        target={'in':2,'out':8,'enabled':True,'reviewed':True,'transcript':'Corrected customer words',
                'cues':[{'start':.5,'end':1.5,'text':'Corrected customer words'}]}
        draft={'template':'class-recap','mode':'mix','duration':5,'font':'clean','media':[{'key':'local/video.mp4','in':2,'out':8}],
               'transcripts':{'local/video.mp4':target}}
        result=compile_timeline(draft,assets)
        caption=next(o for o in result['tracks']['text'] if o['position']=='timed-caption')
        self.assertEqual((caption['start'],caption['end'],caption['text']),(.5,1.5,'Corrected customer words'))
        target['reviewed']=False
        with self.assertRaisesRegex(PlanError,'Review the transcript'):compile_timeline(draft,assets)
        compile_timeline(draft,assets,for_export=False)
        target['transcription_source']={'key':'local/other.mp4','in':2,'out':8}
        with self.assertRaisesRegex(PlanError,'source or speech range changed'):compile_timeline(draft,assets,for_export=False)
