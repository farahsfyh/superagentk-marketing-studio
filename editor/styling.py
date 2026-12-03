"""Typography drawn from the same style settings as the browser preview."""
import re
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from .render import wrap


def text_layer(text, width, height, top, font_path, style, destination, *, max_height=.22):
    layer=Image.new('RGBA',(width,height))
    draw=ImageDraw.Draw(layer)
    size=max(10,int(min(width*.065,height*.045)*style.get('font_scale',1)))
    while True:
        face=ImageFont.truetype(str(font_path),size)
        lines=wrap(draw,text,face,width*.8)
        if (len(lines)<=4 and len(lines)*size*1.4<=height*max_height) or size<=10:
            break
        size-=1
    palette=style['palette'];preset=style.get('text_preset','label')
    padding=size*.45;line_height=size*1.4
    block_width=min(width*.9,max(draw.textlength(line,font=face) for line in lines)+padding*2)
    x=(width-block_width)/2;y=height*top
    bottom=y+len(lines)*line_height
    if preset=='label':
        draw.rounded_rectangle((x,y-padding/2,x+block_width,bottom+padding/2),radius=size*.28,fill=palette['background'])
        draw.rounded_rectangle((x+padding,y-padding/2,x+block_width-padding,y-padding/2+max(2,size*.08)),radius=2,fill=palette['accent'])
    elif preset=='lower-third':
        x=width*.08;block_width=width*.84
        draw.rounded_rectangle((x,y-padding/2,x+block_width,bottom+padding/2),radius=size*.18,fill=palette['background'])
        draw.rectangle((x,y-padding/2,x+max(3,width*.012),bottom+padding/2),fill=palette['accent'])
    bold=max(1,round(size*.025)) if style.get('font_weight',400)==700 else 0
    if style.get('text_shadow',True) and preset in ('clean','outline'):
        shadow=Image.new('RGBA',(width,height));sd=ImageDraw.Draw(shadow)
        for index,line in enumerate(lines):
            w=draw.textlength(line,font=face)
            sd.text(((width-w)/2+size*.06,y+index*line_height+size*.08),line,font=face,fill=(0,0,0,170),anchor='lt',stroke_width=bold)
        layer=Image.alpha_composite(layer,shadow.filter(ImageFilter.GaussianBlur(max(1,size*.08))))
        draw=ImageDraw.Draw(layer)
    for index,line in enumerate(lines):
        w=draw.textlength(line,font=face)
        point=((width-w)/2,y+index*line_height)
        if preset=='outline':
            draw.text(point,line,font=face,fill=palette['text'],anchor='lt',stroke_width=max(2,int(size*.09)),stroke_fill=palette['background'])
        draw.text(point,line,font=face,fill=palette['text'],anchor='lt',stroke_width=bold,stroke_fill=palette['text'])
        keyword=style.get('highlight_word','')
        if keyword:
            for match in re.finditer(r'\w+',line):
                if match.group().casefold()==keyword.casefold():
                    hx=point[0]+draw.textlength(line[:match.start()],font=face)
                    draw.text((hx,point[1]),match.group(),font=face,fill=style.get('highlight_color',palette['accent']),anchor='lt',
                              stroke_width=max(2,int(size*.09)) if preset=='outline' else bold,
                              stroke_fill=palette['background'] if preset=='outline' else style.get('highlight_color',palette['accent']))
    layer.save(destination)
