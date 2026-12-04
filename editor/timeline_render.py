"""Render original images, video and audio from the phase-one timeline."""
from pathlib import Path
import copy
import json
import re
import os

from PIL import Image, ImageOps

from .plan import require, FORMATS
from .render import ffmpeg, probe, checksum, run
from .timeline import fonts
from .styling import text_layer


def render_timeline(timeline, store, root, quality='export'):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if timeline.get('before_after_reel'):
        from .before_after_reel import render
        return render(timeline, store, root, quality)
    if timeline.get('countdown_reel'):
        from .countdown_reel import render
        return render(timeline, store, root, quality)
    if timeline.get('recap_reel'):
        from .recap_reel import render
        return render(timeline, store, root, quality)
    if timeline.get('tips_reel'):
        from .tips_reel import render
        return render(timeline,store,root,quality)
    if timeline.get('testimonial_reel'):
        from .testimonial_reel import render
        return render(timeline,store,root,quality)
    if timeline.get('showcase_reel'):
        from .showcase_reel import render
        return render(timeline,store,root,quality)
    if timeline.get('promo_reel'):
        from .promo_reel import render
        return render(timeline, store, root, quality)
    width, height = timeline['width'], timeline['height']
    require((width, height) in FORMATS.values(), 'Unsupported export dimensions.')
    if quality == 'preview':
        factor = 360 / min(width, height)
        width, height = round(width * factor / 2) * 2, round(height * factor / 2) * 2
    clips = sorted(timeline['tracks']['video'] + timeline['tracks']['image'], key=lambda c: c['start'])
    require(clips, 'Add media before rendering.')
    photo_story = timeline.get('layout') == 'photo-story'
    normal = f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps=30,format=yuv420p'
    for index, clip in enumerate(clips):
        source = None if clip['kind']=='card' else store.path(clip.get('render_key', clip['key']))
        if clip['kind']=='card':
            image_path=root/f'card-{index}.png'
            Image.new('RGB',(width,height),timeline['style']['palette']['background']).save(image_path)
            args=['-loop','1','-framerate','30','-i',str(image_path)]
        elif clip['kind'] == 'image':
            image_path = root / f'image-{index}.png'
            with Image.open(source) as image:
                require(image.width * image.height <= 40_000_000, 'Use an image smaller than 40 megapixels.')
                image = ImageOps.exif_transpose(image).convert('RGB')
                if photo_story:
                    photo = ImageOps.contain(image, (round(width * .9), round(height * .4)),
                                             Image.Resampling.LANCZOS)
                    image = Image.new('RGB', (width, height), timeline['style']['palette']['background'])
                    image.paste(photo, ((width - photo.width) // 2, round(height * .33 - photo.height / 2)))
                image.save(image_path)
            args = ['-loop', '1', '-framerate', '30', '-i', str(image_path)]
        else:
            args = ['-ss', str(clip['in']), '-t', str(clip['out'] - clip['in']), '-i', str(source)]
        if not clip['audio']:
            args += ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        video_filter = normal
        if clip.get('interview'):
            video_filter=f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}:(in_w-out_w)*{clip.get("focus_x",.5)}:(in_h-out_h)*{clip.get("focus_y",.42)},setsar=1,fps=30,format=yuv420p'
        if 'zoom' in clip['effects'] and not photo_story:
            video_filter += f",zoompan=z='1+0.08*on/{max(1,clip['duration']*30)}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={width}x{height}:fps=30"
        if 'warm' in clip['effects']:
            video_filter += ',colorbalance=rs=.05:bs=-.04'
        if 'mono' in clip['effects']:
            video_filter += ',hue=s=0'
        video_filter += f",tpad=stop_mode=clone:stop_duration={clip['duration']},trim=duration={clip['duration']},setpts=PTS-STARTPTS"
        audio_index = 0 if clip['audio'] else 1
        fades=f",afade=t=in:d=0.03,afade=t=out:st={max(0,clip['duration']-.03)}:d=0.03" if timeline.get('interview') else ''
        filters = f"[0:v]{video_filter}[v];[{audio_index}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={clip['duration']},asetpts=PTS-STARTPTS{fades}[a]"
        ffmpeg(args + ['-filter_complex', filters, '-map', '[v]', '-map', '[a]', '-t', str(clip['duration']),
                      '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-threads', '2', '-pix_fmt', 'yuv420p',
                      '-c:a', 'aac', '-ar', '48000', '-ac', '2', f'clip-{index}.mp4'], root)
    if timeline.get('interview'):
        (root/'concat.txt').write_text(''.join(f"file 'clip-{i}.mp4'\n" for i in range(len(clips))),encoding='utf-8')
        ffmpeg(['-f','concat','-safe','1','-i','concat.txt','-c','copy','assembled.mp4'],root)
        return finish_timeline(timeline,store,root,width,height)
    args, filters = [], []
    for index in range(len(clips)):
        args += ['-i', f'clip-{index}.mp4']
        filters += [f'[{index}:v]settb=AVTB,setpts=PTS-STARTPTS[v{index}]', f'[{index}:a]asetpts=PTS-STARTPTS[a{index}]']
    v, a = 'v0', 'a0'
    end = clips[0]['duration']
    for index, clip in enumerate(clips[1:], 1):
        overlap = clip['transition']['seconds']
        nv, na = f'joinedv{index}', f'joineda{index}'
        if overlap:
            filters += [f'[{v}][v{index}]xfade=transition={clip["transition"]["type"]}:duration={overlap}:offset={end-overlap}[{nv}]',
                        f'[{a}][a{index}]acrossfade=d={overlap}:c1=tri:c2=tri[{na}]']
        else:
            filters += [f'[{v}][{a}][v{index}][a{index}]concat=n=2:v=1:a=1[{nv}][{na}]']
        end += clip['duration'] - overlap
        v, a = nv, na
    ffmpeg(args + ['-filter_complex', ';'.join(filters), '-map', f'[{v}]', '-map', f'[{a}]', '-t', str(timeline['duration']),
                  '-c:v', 'libx264', '-preset', 'veryfast', '-threads', '2', '-pix_fmt', 'yuv420p', '-c:a', 'aac', 'assembled.mp4'], root)
    return finish_timeline(timeline, store, root, width, height)


def finish_timeline(timeline, store, root, width=None, height=None):
    root=Path(root).resolve()
    if width is None or height is None:
        info=probe(root/'assembled.mp4')
        width,height=info['video']['width'],info['video']['height']
    clips=sorted(timeline['tracks']['video']+timeline['tracks']['image'],key=lambda c:c['start'])
    style = timeline['style']
    font = fonts().get(style['font'], {}).get('path') or store.path(style['font'])
    args, filters, current = ['-i', 'assembled.mp4'], [], '0:v'
    photo_story = timeline.get('layout') == 'photo-story'
    if photo_story:
        for number, card in enumerate(timeline.get('story_cards', [])):
            colour = style['palette']['background'].replace('#', '0x')
            output = f'storycard{number}'
            filters.append(f"[{current}]drawbox=x=0:y=0:w=iw:h=ih:color={colour}:t=fill:enable='gte(t,{card['start']})*lt(t,{card['end']})'[{output}]")
            current = output
    overlays = list(timeline['tracks']['text'])
    for clip in clips:
        if clip['caption']:
            overlays.append({'text': clip['caption'], 'start': clip['start'], 'end': clip['start'] + clip['duration'], 'position': 'caption'})
    index = 1
    qr = timeline.get('website_qr') if photo_story else None
    if qr:
        from .qr import qr_image
        image = qr_image(qr['url'], round(min(width, height) * .24))
        image.save(root / 'website-qr.png')
        args += ['-i', 'website-qr.png']
        y = round(height * .33 - image.height / 2)
        filters.append(f"[{current}][{index}:v]overlay=x=(W-w)/2:y={y}:enable='gte(t,{qr['start']})*lt(t,{qr['end']})'[websiteqr]")
        current = 'websiteqr'
        index += 1
    for overlay in overlays:
        corner=style.get('logo_corner','top-right')
        title_top=.24 if style.get('logo') and corner.startswith('top') else .15
        caption_top=.58 if style.get('logo') and corner.startswith('bottom') else .7
        position=overlay['position']
        top={'title':title_top,'cta':caption_top,'footer':.88,'poster':.35,'endcard':.35,'question':.24,'speaker':.82,'caption':.63}.get(position,caption_top)
        overlay_style=copy.deepcopy(style);overlay_font=font
        if (timeline.get('interview') and position in ('caption','speaker','question')) or position=='timed-caption':
            overlay_style.update(text_preset='lower-third' if position=='speaker' else 'outline',font_weight=700)
            overlay_style['font_scale']=style.get('font_scale',1)*(.65 if position=='speaker' else .85 if position=='question' else 1.05)
            overlay_style['palette']['text']='#ffffff';overlay_style['palette']['background']='#111111'
            caption_font=style.get('caption_font',style['font'])
            overlay_font=fonts().get(caption_font,{}).get('path') or store.path(caption_font)
            overlay_style['highlight_word']=overlay.get('highlight','')
            overlay_style['highlight_color']=style.get('caption_highlight',style['palette']['accent'])
        if position=='footer':overlay_style['font_scale']=.65
        png=root/f'text-{index}.png'
        if photo_story and position in ('story-headline', 'story-subline'):
            top = .56 if position == 'story-headline' else .68
            overlay_style['highlight_word'] = overlay.get('highlight', '')
            if position == 'story-subline':
                overlay_style['font_scale'] *= .72
            text_layer(overlay['text'], width, height, top, overlay_font, overlay_style, png, max_height=.10)
        else:
            text_layer(overlay['text'],width,height,top,overlay_font,overlay_style,png)
        args += ['-i', png.name]
        output = f'overlay{index}'
        filters.append(f"[{current}][{index}:v]overlay=enable='gte(t,{overlay['start']})*lt(t,{overlay['end']})'[{output}]")
        current = output
        index += 1
    if style['logo']:
        logo = root / 'logo.png'
        with Image.open(store.path(style['logo'])) as image:
            image=image.convert('RGBA')
            image.thumbnail((max(1,int(width*style.get('logo_size',.16))),max(1,int(height * (.075 if photo_story else .16)))),Image.Resampling.LANCZOS)
            opacity=style.get('logo_opacity',1)
            image.putalpha(image.getchannel('A').point(lambda a:round(a*opacity)))
            image.save(logo)
        args += ['-i', logo.name]
        corner=style.get('logo_corner','top-right')
        logo_x=str(width//18) if corner.endswith('left') else f'W-w-{width//18}'
        logo_y=str(height//24) if corner.startswith('top') else f'H-h-{height//24}'
        filters += [f'[{current}][{index}:v]overlay={logo_x}:{logo_y}[branded]']
        current = 'branded'
        index += 1
    accent = style['palette']['accent'].replace('#', '0x')
    if not (timeline.get('before_after_reel') or timeline.get('countdown_reel') or timeline.get('recap_reel') or timeline.get('promo_reel') or timeline.get('showcase_reel') or timeline.get('testimonial_reel') or timeline.get('tips_reel')):
        filters += [f'color=c={accent}:s={width}x{max(4,height//128)}:r=30:d={timeline["duration"]}[progress]',
                    f'[{current}][progress]overlay=x=\'-w+w*t/{timeline["duration"]}\':y=H-h[withprogress]']
        current = 'withprogress'
    audio_start = len(filters)
    audio = '0:a'
    if timeline.get('narration_key'):
        args += ['-i', str(store.path(timeline['narration_key']))]
        filters += [f'[{index}:a]aresample=48000,aformat=channel_layouts=stereo[narration]',
                    '[0:a][narration]amix=inputs=2:duration=first:normalize=0[spoken]']
        audio = 'spoken'
        index += 1
    for music in timeline['tracks']['audio']:
        args += ['-stream_loop', '-1', '-i', str(store.path(music['key']))]
        filters += [f'[{index}:a]aresample=48000,aformat=channel_layouts=stereo,volume={music["volume"]},atrim=duration={timeline["duration"]},afade=t=out:st={max(0,timeline["duration"]-1)}:d=1[music]']
        if music['duck']:
            filters += [f'[{audio}]asplit=2[voice][control]', '[music][control]sidechaincompress=threshold=0.025:ratio=8:attack=20:release=350[ducked]', '[voice][ducked]amix=inputs=2:duration=first:normalize=0[mixed]']
        else:
            filters += [f'[{audio}][music]amix=inputs=2:duration=first:normalize=0[mixed]']
        audio = 'mixed'
    if timeline.get('interview') or timeline.get('normalize_audio'):
        target_tp = '-1.5' if timeline.get('before_after_reel') or timeline.get('countdown_reel') or timeline.get('recap_reel') or timeline.get('promo_reel') or timeline.get('showcase_reel') or timeline.get('testimonial_reel') or timeline.get('tips_reel') else '-1'
        # Analyse the exact mixed stream, then apply the measured second pass.
        measure = filters[audio_start:] + [f'[{audio}]loudnorm=I=-14:TP={target_tp}:LRA=11:print_format=json[measure]']
        analysis = run([os.environ.get('FFMPEG', 'ffmpeg'), '-hide_banner', '-nostdin', '-loglevel', 'info',
                        '-filter_complex_threads', '1', '-protocol_whitelist', 'file,pipe', *args,
                        '-filter_complex', ';'.join(measure), '-map', '[measure]',
                        '-t', str(timeline['duration']), '-f', 'null', '-'], root)
        matches=re.findall(r'\{[^{}]*"input_i"[^{}]*\}',analysis.stderr.decode(errors='replace'),re.S)
        require(matches,'Could not measure audio loudness.')
        loudness=json.loads(matches[-1])
        require(all(str(loudness[k]) not in ('-inf','inf','nan') for k in ('input_i','input_tp','input_lra','input_thresh','target_offset')),'Audio is silent or cannot be measured.')
        normalizer=(f"loudnorm=I=-14:TP={target_tp}:LRA=11:measured_I={loudness['input_i']}:measured_TP={loudness['input_tp']}:"
                    f"measured_LRA={loudness['input_lra']}:measured_thresh={loudness['input_thresh']}:offset={loudness['target_offset']}:linear=true")
        filters.append(f'[{audio}]{normalizer}[finalaudio]')
    else:
        filters.append(f'[{audio}]alimiter=limit=.95[finalaudio]')
    video_map = f'[{current}]' if current != '0:v' else '0:v'
    ffmpeg(args + ['-filter_complex', ';'.join(filters), '-map', video_map, '-map', '[finalaudio]',
                  '-t', str(timeline['duration']), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-threads', '2',
                  '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-movflags', '+faststart', 'output.mp4'], root)
    output = root / 'output.mp4'
    metadata = probe(output)
    require(abs(metadata['duration'] - timeline['duration']) < .12, 'Export duration differs from the timeline.')
    require((metadata['video']['width'], metadata['video']['height']) == (width, height), 'Export dimensions differ from the timeline.')
    require(metadata['audio'], 'The export lost its audio stream.')
    ffmpeg(['-i', str(output), '-frames:v', '1', 'thumbnail.jpg'], root)
    return {'verification':timeline.get('verification',{}), 'social_caption':timeline.get('social_caption',''), 'captions_srt':timeline.get('captions_srt',''), 'path': output, 'thumbnail': root / 'thumbnail.jpg', 'duration': metadata['duration'], 'width': width, 'height': height,
            'checksum': checksum(output), 'review_required': ['Check crops and text placement', 'Listen to the final audio', 'Check permission for every person and media asset']+(['Re-transcribe the finished interview and verify the words and cuts'] if timeline.get('interview') else [])}
