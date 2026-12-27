"""One pass of the 4.00 English camera controls guided by visible pixels.
Every guard waits on mismatch. Manual contacts cancel the entire remainder.
Only for the acceptance run. Never used by the interactive camera.
"""
from hashlib import sha256
from desk import IDLE,M_VIEW,MENU_TV

AUTO_LIVE=IDLE+('fab88e15712884e9','5212641641120e11')
SETUP='2b3b188552f6'
POP='9e685f9418e1'
ALERT='3d2c42706365'
# Region of highlighted row, active tab and whether the group column
# has the highlight. The 1/57 and 2/57 rows occupy the same y span.
STEPS=[
    ('u',47,97,'4910d60b1968',True),
    ('u',47,97,'8b37028480b5',True),
    *[(c,y,y+50,SETUP,True) for c,y in zip('uuuur',(312,259,206,153,100))],
    ('d',44,94,SETUP,False),('e',97,147,SETUP,False),
    *[(c,y,y+46,POP,True) for c,y in zip('uuue',(296,246,196,146))],
    ('u',341,394,ALERT,False),('e',275,328,ALERT,False),
    ('m',97,147,SETUP,False)]
def regions(pixels):
    if len(pixels)!=614400:return None
    lines=[pixels[k:k+1280]for k in range(0,len(pixels),1280)]
    orange=b'\x0f\xa3'
    rows=[y for y,row in enumerate(lines) if row.count(orange)>40]
    if not rows:return None
    tab=sha256(b''.join(row[:96]for row in lines[42:425])).hexdigest()[:12]
    group=sum(row[96:268].count(orange)for row in lines[42:425])>500
    return rows[0],rows[-1],tab,group

class Tour:
    keys='5]ml'+''.join(s[0] for s in STEPS)
    def __init__(self):
        self.index=0
        self.live=self.warned=None
        self.code=''
        self.features=None
    def poll(self,d,ts):
        if self.index>=len(self.keys):return
        if not self.live:
            if not (d.tmp/'scan-4-001.bin').is_file():return
            self.live=ts
            d.log('first_scan','R4')
        if self.code!=d.code:
            self.code=d.code
            self.features=regions((d.dest/'screen.r5').read_bytes())
        age=ts-self.live
        gap=ts-d.last
        i=self.index
        if i==0:ok=age>=44 and d.code.startswith(AUTO_LIVE)
        elif i==1:ok=gap>=12 and d.code.startswith(M_VIEW)
        elif i==2:ok=gap>=8 and d.code.startswith(M_VIEW)
        elif i==3:ok=d.code.startswith(MENU_TV)
        else:ok=ts-d.since>=.35 and self.features==STEPS[i-4][1:]
        if ok:
            d.button(self.keys[i],'test',ts)
            self.index+=1
        elif self.warned!=i and (age>48 if not i else gap>(18 if i==1 else 11 if i==2 else 6)):
            self.warned=i
            d.log('guide_wait',str(i)+'/'+str(self.features).replace(' ',''))
