"""Prepare SDR working media without changing uploaded originals."""
from .render import probe, ffmpeg
from .plan import require


def prepare_video(store, key):
    original = store.path(key)
    info = probe(original, allow_hdr=True)
    require(0 < info['duration'] <= 900, 'Use clips under 15 minutes.')
    source = original
    metadata = {'duration': info['duration'], 'audio': info['audio']}
    if info['video'].get('color_transfer') in ('smpte2084', 'arib-std-b67'):
        normalized_key = key + '-sdr.mp4'
        source = store.path(normalized_key)
        # Linear-light tone mapping converts PQ/HLG to display-referred BT.709.
        filters = ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,'
                   'tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p')
        ffmpeg(['-i', str(original), '-map', '0:v:0', '-map', '0:a:0?', '-vf', filters,
                '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-crf', '20',
                '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709',
                '-x264-params', 'colorprim=bt709:transfer=bt709:colormatrix=bt709',
                '-c:a', 'aac', '-movflags', '+faststart', str(source)], original.parent)
        normalized = probe(source)
        require(abs(normalized['duration'] - info['duration']) < .12, 'HDR conversion changed the source duration.')
        require(normalized['audio'] == info['audio'], 'HDR conversion changed the source audio tracks.')
        metadata.update(render_key=normalized_key, hdr_normalized=True)
    preview_key, thumb_key = key + '-preview.mp4', key + '-thumb.jpg'
    ffmpeg(['-i', str(source), '-vf', 'scale=360:640:force_original_aspect_ratio=decrease:force_divisible_by=2',
            '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-crf', '28', '-c:a', 'aac',
            '-movflags', '+faststart', str(store.path(preview_key))], original.parent)
    ffmpeg(['-i', str(store.path(preview_key)), '-frames:v', '1', str(store.path(thumb_key))], original.parent)
    metadata.update(proxy=preview_key, thumbnail=thumb_key)
    return metadata
