import align as core
from workflow import *
import math
import numpy as np
import cv2 as cv
def sample():
    RUNS.mkdir(exist_ok=True)
    d=Path(tempfile.mkdtemp(prefix='sample-',dir=RUNS))
    plate=d/'River_plate.mov';take=d/'River_take.mov'
    rng=np.random.default_rng(72)
    bg=np.zeros((540,960,3),np.uint8)
    bg[:]=np.linspace([48,32,28],[90,62,17],540)[:,None,:]
    for k in range(500):
        x,y=rng.integers([0,0],[960,540])
        cv.circle(bg,(int(x),int(y)),int(rng.integers(1,6)),(140,100,60),-1)
    for k in range(16):
        cv.polylines(bg,[np.int32([(x,270+55*np.sin(x/120+k/15)+k*18) for x in range(960)])],False,(151,151,62),2)
    cv.putText(bg,'NORTH / 07',(140,186),cv.FONT_HERSHEY_DUPLEX,2.5,(202,223,187),5,cv.LINE_AA)
    cv.putText(bg,'OPTICAL REGISTRATION    +    TEST PLATE',(145,224),0,.62,(216,180,152),1,cv.LINE_AA)
    for f,order in [(plate,list(range(72))),(take,[i for i in range(2,70) if i not in [22,47] for _ in range(3 if i==32 else 1)])]:
        writer=core.encoder(f,960,540,'24',dict(tc='01:00:00:00',color=['bt709']*3))
        for i in order:
            m=cv.getRotationMatrix2D((480,270),math.sin(i/10)*1.7,1.02+i*.002)
            m[:,2]+=[np.sin(i/6)*8,np.cos(i/5)*4]
            img=cv.warpAffine(bg,m,(960,540))
            cv.circle(img,(95+i*10,335+round(34*np.sin(i*.18))),38,(38,130,255),-1,cv.LINE_AA)
            if f==take:
                img=cv.warpAffine(img,np.array([[1.016,0,-4.],[0,1.012,-5.]]),(960,540))
            writer.stdin.write((img.astype('uint16')*257).tobytes())
        writer.stdin.close()
        if writer.wait():raise ValueError('Sample generation failed')
    save(d/'truth.json',order)
    return create([plate,take])
if __name__=='__main__':print(sample().name)
