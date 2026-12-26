#!/usr/bin/env python3
"""Synthetic screenshot fixture; zero real accounts or contact data."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin


def generate(path):
    im=Image.new('RGB',(1060,620),'#ffffff')
    d=ImageDraw.Draw(im)
    try:
        title=ImageFont.truetype('DejaVuSans.ttf',35)
        font=ImageFont.truetype('DejaVuSans.ttf',32)
    except OSError:
        title=font=ImageFont.load_default(size=30)
    d.rectangle((0,0,1060,75),fill='#243847')
    d.text((24,16),'DEMO — Synthetic contact panel',fill='white',font=title)
    entries=['Email: demo@example.invalid','Phone: +1 (202) 555-0142','Network: 192.0.2.14','Password: NOT_REAL_DEMO_SECRET','Verification code: 123456','Public example: weather is sunny.']
    for i,line in enumerate(entries):
        y=105+i*77
        d.rounded_rectangle((24,y-6,1035,y+58),radius=8,outline='#b8c5cc',fill='#f3f6f7',width=2)
        d.text((40,y),line,font=font,fill='#182e39')
    meta=PngImagePlugin.PngInfo();meta.add_text('Comment','Synthetic test metadata only')
    im.save(path,pnginfo=meta)

if __name__=='__main__':generate(Path(__file__).parent/'synthetic-screenshot.png')
