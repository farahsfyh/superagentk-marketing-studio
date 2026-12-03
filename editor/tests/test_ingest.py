import subprocess
import tempfile
import unittest

from editor.local import LocalStore
from editor.ingest import prepare_video
from editor.render import checksum, probe
from editor.plan import PlanError
from editor.timeline import compile_timeline
from editor.timeline_render import render_timeline
from pathlib import Path
from editor.tests.test_engine import executable
from editor.tests.test_timeline import draft


@unittest.skipUnless(executable('ffmpeg') and executable('ffprobe'), 'Install FFmpeg and FFprobe.')
class HDRIngestTests(unittest.TestCase):
    def test_landscape_speech_upload_produces_even_sized_browser_proxy(self):
        with tempfile.TemporaryDirectory() as root:
            store=LocalStore(root);store.path('local').mkdir()
            key='local/landscape.mp4'
            subprocess.run([executable('ffmpeg'),'-v','error','-y','-f','lavfi','-i','color=s=640x360:r=30',
                            '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','1',
                            '-c:v','libx264','-c:a','aac',str(store.path(key))],check=True)
            metadata=prepare_video(store,key)
            proxy=probe(store.path(metadata['proxy']))
            self.assertEqual(proxy['video']['width']%2,0)
            self.assertEqual(proxy['video']['height']%2,0)
            self.assertTrue(proxy['audio'])

    def test_pq_and_hlg_normalize_to_sdr_without_changing_originals(self):
        for transfer in ('smpte2084', 'arib-std-b67'):
            with self.subTest(transfer=transfer), tempfile.TemporaryDirectory() as root:
                store = LocalStore(root)
                key = 'local/source.mp4'
                store.path('local').mkdir()
                subprocess.run([executable('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=160x240:r=30',
                                '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '1',
                                '-c:v', 'libx264', '-pix_fmt', 'yuv420p10le', '-color_primaries', 'bt2020',
                                '-color_trc', transfer, '-colorspace', 'bt2020nc',
                                '-x264-params', f'colorprim=bt2020:transfer={transfer}:colormatrix=bt2020nc',
                                '-c:a', 'aac', str(store.path(key))], check=True)
                original_checksum = checksum(store.path(key))
                with self.assertRaises(PlanError):
                    probe(store.path(key))
                metadata = prepare_video(store, key)
                self.assertTrue(metadata['hdr_normalized'])
                self.assertEqual(checksum(store.path(key)), original_checksum)
                normalized = probe(store.path(metadata['render_key']))
                self.assertEqual(normalized['video']['color_transfer'], 'bt709')
                self.assertEqual(normalized['video']['color_space'], 'bt709')
                self.assertTrue(normalized['audio'])
                self.assertTrue(store.path(metadata['proxy']).is_file())
                self.assertTrue(store.path(metadata['thumbnail']).is_file())
                p = draft()
                p['media'] = [{'key': key}]
                timeline = compile_timeline(p, [{'key': key, 'kind': 'video', **metadata}])
                clip = timeline['tracks']['video'][0]
                self.assertEqual(clip['key'], key)
                self.assertEqual(clip['render_key'], metadata['render_key'])
                if transfer == 'smpte2084':
                    exported = render_timeline(timeline, store, Path(root)/'export', 'preview')
                    self.assertAlmostEqual(exported['duration'], 5, delta=.1)
