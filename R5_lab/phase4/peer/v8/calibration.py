"""Deterministic 3:2 optical test input. All coordinates are in source pixels."""
from PIL import Image,ImageDraw
from pathlib import Path

SIZE=(9504,6336)
# Three rows at x=3456..6048, each has its own spatial frequency.
LINES=((2112,24),(2976,12),(3840,8))
SWATCHES=('#df6c47','#22a79b','#6e91d5','#e4b342','#6756a4','#94b746')
def write_target(path):
    w,h=SIZE
    im=Image.new('RGB',SIZE,'#162638')
    d=ImageDraw.Draw(im)
    for i in range(12):
        d.rectangle((0,i*528,w,(i+1)*528-1),fill=(25+i,39+i*2,54+i*2))
    d.rectangle((92,92,w-92,h-92),outline='#a1bcc4',width=20)
    for i in range(1,30):
        k=150 if i%5==0 else 75
        x=round(w*i/30)
        d.line((x,112,x,112+k),fill='#eac38a',width=14)
        d.line((x,h-112,x,h-112-k),fill='#eac38a',width=14)
    for i,color in enumerate(SWATCHES):
        left=672+i*1376
        d.rectangle((left,544,left+1280,1456),fill=color)
        gray=36+35*i
        d.rectangle((left,h-1456,left+1280,h-544),fill=(gray,)*3)
    for x in (1760,w-1760):
        y=3168
        for r in range(1152,0,-96):
            d.ellipse((x-r,y-r,x+r,y+r),fill='#f2dba2' if r%192==0 else '#1c3349')
        d.ellipse((x-420,y-420,x+420,y+420),fill='#1c3349')
        d.line((x-400,y,x+400,y),fill='#5bdabc',width=16)
        d.line((x,y-400,x,y+400),fill='#5bdabc',width=16)
        d.ellipse((x-92,y-92,x+92,y+92),fill='#d35942')
    for top,period in LINES:
        d.rectangle((3300,top-112,6204,top+496),fill='#90b6c0')
        for x in range(3456,6048,period):
            for j,c in enumerate(((39,)*3,(214,)*3)):
                left=x+j*period//2
                d.rectangle((left,top,left+period//2-1,top+383),fill=c)
    im.save(path,'PNG',compress_level=3)

if __name__=='__main__':
    target=Path(__file__).resolve().parents[1]/'out/scene8.png'
    write_target(target)
    print(target,target.stat().st_size)

