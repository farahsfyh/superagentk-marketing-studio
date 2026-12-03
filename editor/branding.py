"""Conservative logo preparation: remove a uniform outer matte, never redraw."""
from collections import deque
from statistics import median

from PIL import Image, ImageOps


def transparent_logo(source, destination):
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened).convert('RGBA')
    image.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
    alpha = image.getchannel('A')
    status = 'already-transparent'
    if alpha.getextrema()[0] >= 250:
        width, height = image.size
        pixels = image.load()
        corners = [pixels[x,y][:3] for x,y in [(0,0),(width-1,0),(0,height-1),(width-1,height-1)]]
        background = tuple(int(median(c[channel] for c in corners)) for channel in range(3))
        close = lambda colour: max(abs(colour[c]-background[c]) for c in range(3)) <= 42
        if sum(close(c) for c in corners) >= 3:
            visited = bytearray(width * height)
            queue = deque()
            def enqueue(x,y):
                index=y*width+x
                if not visited[index]:
                    visited[index]=1
                    if close(pixels[x,y]):
                        queue.append((x,y))
            for x in range(width):
                enqueue(x,0);enqueue(x,height-1)
            for y in range(height):
                enqueue(0,y);enqueue(width-1,y)
            while queue:
                x,y=queue.popleft()
                r,g,b,_=pixels[x,y]
                pixels[x,y]=(r,g,b,0)
                if x:enqueue(x-1,y)
                if x+1<width:enqueue(x+1,y)
                if y:enqueue(x,y-1)
                if y+1<height:enqueue(x,y+1)
            if image.getchannel('A').getbbox():
                status='removed'
            else:
                # A full-bleed solid mark is not background; preserve it.
                with Image.open(source) as opened:
                    image=ImageOps.exif_transpose(opened).convert('RGBA')
                    image.thumbnail((2000,2000),Image.Resampling.LANCZOS)
                status='kept-original'
        else:
            status='kept-original'
    bounds=image.getchannel('A').getbbox()
    if bounds:
        image=image.crop(bounds)
    image.save(destination,format='PNG')
    return status


def prepare_logo(store, key):
    working_key=key+'-transparent.png'
    status=transparent_logo(store.path(key),store.path(working_key))
    return {'transparent_key':working_key,'background_cleanup':status}


def validate_brand(value):
    from .plan import require
    import re
    require(isinstance(value,dict),'Brand details must be an object.')
    result={}
    for field,limit in [('name',100),('website',200),('cta',160)]:
        text=value.get(field,'')
        require(isinstance(text,str) and len(text)<=limit and not any(ord(c)<32 for c in text),f'Invalid brand {field}.')
        result[field]=text.strip()
    if result['website']:
        require(not re.search(r'\s',result['website']) and not re.match(r'(?i)(javascript|data|file):',result['website']),'Use a public website URL.')
    return result
