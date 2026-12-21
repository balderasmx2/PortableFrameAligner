"""Short-shot conform. Coordinates are zero based. Every sample is a real take frame."""
from pathlib import Path
import os,subprocess as sp,json,math,csv,re,hashlib
from fractions import Fraction
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import cv2 as cv

cv.setNumThreads(1)
cv.setRNGSeed(42)
POOL=ThreadPoolExecutor(max_workers=5)
FF=['ffmpeg','-nostdin','-v','error','-xerror','-threads','4']

def run(args):
    return sp.check_output([str(x) for x in args],stderr=sp.PIPE)

def sha(f):
    with open(f,'rb') as h:return hashlib.file_digest(h,'sha256').hexdigest()

def probe(f):
    x=json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',f]))
    v=next(s for s in x['streams'] if s['codec_type']=='video')
    rate=Fraction(v['avg_frame_rate'])
    if rate<=0 or rate!=Fraction(v['r_frame_rate']):raise ValueError('Use a constant-rate plate and take')
    if v.get('sample_aspect_ratio','1:1') not in ['1:1','N/A'] or v['width']%2 or v['height']%2:
        raise ValueError('Use square pixels and even dimensions')
    if v.get('color_transfer') in ('arib-std-b67','smpte2084') or v.get('field_order','unknown') not in ('progressive','unknown') or any(s.get('rotation') for s in v.get('side_data_list',[])):
        raise ValueError('Use progressive SDR without rotation metadata')
    tc=v.get('tags',{}).get('timecode') or x['format'].get('tags',{}).get('timecode')
    if tc and not re.fullmatch(r'\d\d:\d\d:\d\d:\d\d',tc):raise ValueError('Drop-frame or invalid timecode. Supply non-drop sources.')
    return dict(name=Path(f).name,w=v['width'],h=v['height'],fps=str(rate),tc=tc,frames=int(v.get('nb_frames') or 0),
                sha256=sha(f),pixel=v['pix_fmt'],color=[v.get(k,'unknown') for k in ['color_primaries','color_transfer','color_space']])

def tc(ref,n):
    rate=round(Fraction(ref['fps']))
    h,m,s,f=map(int,(ref['tc'] or '00:00:00:00').split(':'))
    secs,fr=divmod(((h*60+m)*60+s)*rate+f+n,rate)
    return f'{secs//3600%24:02}:{secs//60%60:02}:{secs%60:02}:{fr:02}'

def decode(f,w,h,gray=False):
    opts=['-vf',f'scale={w}:{h}:flags=area'] if gray else []
    size=w*h*(1 if gray else 6)
    with sp.Popen(FF+['-i',str(f),'-map','0:v:0','-an',*opts,'-fps_mode','passthrough','-f','rawvideo','-pix_fmt','gray' if gray else 'bgr48le','-'],stdout=sp.PIPE) as proc:
        try:
            while True:
                data=proc.stdout.read(size)
                if not data:break
                if len(data)!=size:raise ValueError('Partial decoded frame')
                yield np.frombuffer(data,np.uint8 if gray else '<u2').reshape((h,w) if gray else (h,w,3))
            if proc.wait():raise ValueError('Decode failed')
        finally:
            if proc.poll() is None:proc.kill()

def features(a):
    k,d=cv.SIFT_create(nfeatures=550,contrastThreshold=.025).detectAndCompute(a,None)
    return np.float32([p.pt for p in k]),d

def fit(pair):
    (src,d),(ref,e)=pair
    if d is None or e is None or min(len(e),len(d))<12:return None
    good=[m for m,n in cv.BFMatcher().knnMatch(d,e,k=2) if m.distance<.74*n.distance]
    if len(good)<11:return None
    p=np.float32([src[m.queryIdx] for m in good]);q=np.float32([ref[m.trainIdx] for m in good])
    M,ok=cv.estimateAffine2D(p,q,ransacReprojThreshold=1.8,maxIters=1500,confidence=.997)
    if M is None or ok.sum()<max(10,.28*len(p)) or np.linalg.det(M[:,:2])<=0:return None
    sv=np.linalg.svd(M[:,:2],compute_uv=False)
    if sv.min()<.68 or sv.max()>1.45:return None
    return M,p[ok.ravel()>0],q[ok.ravel()>0]

def fallback(pair):
    src,ref=pair
    p=cv.goodFeaturesToTrack(src,350,.008,7)
    if p is None or len(p)<10:return None
    q,ok,_=cv.calcOpticalFlowPyrLK(src,ref,p,None,winSize=(21,21),maxLevel=3)
    back,success,_=cv.calcOpticalFlowPyrLK(ref,src,q,None,winSize=(21,21),maxLevel=3)
    valid=(ok[:,0]>0)&(success[:,0]>0)&(np.linalg.norm(back-p,axis=2)[:,0]<1.2)
    a,b=p[valid,0],q[valid,0]
    if len(a)<10:return None
    M,inside=cv.estimateAffinePartial2D(a,b,ransacReprojThreshold=1.2)
    if M is None or inside.sum()<max(10,.5*len(a)) or not .8<np.linalg.det(M[:,:2])<1.2:return None
    return M,a[inside[:,0]>0],b[inside[:,0]>0]

def path(cost):
    n,m=cost.shape
    parent=np.zeros((n,m),np.int32)
    prev=cost[0].copy()
    for i in range(1,n):
        opts=[np.roll(prev,k)+(.0008 if k==0 else .00035*max(k-1,0)) for k in range(min(m,12))]
        for k,o in enumerate(opts):o[:k]=np.inf
        parent[i]=np.argmin(opts,axis=0)
        prev=np.min(opts,axis=0)+cost[i]
    j=int(prev.argmin());ans=[j]
    for i in range(n-1,0,-1):
        j-=int(parent[i,j]);ans.append(j)
    return ans[::-1]

def rect(seq):
    # Bound persistent dark margins. Never classify edge repetition as a fact.
    mx=np.max(seq,axis=0)
    y,x=np.where(mx>14)
    if not len(x):raise ValueError('No visible content')
    return tuple(map(int,[x.min(),y.min(),x.max()+1,y.max()+1]))

def descriptor(a):
    x=cv.resize(a,(96,54),interpolation=cv.INTER_AREA).astype('f')
    x=x[4:-4,6:-6]
    x-=x.mean()
    return x.ravel()/max(1,np.linalg.norm(x))

def motion(F,w,h):
    pts=np.float32([[x*w,y*h] for x in (.15,.5,.85) for y in (.15,.5,.85)])
    out=[]
    for t in POOL.map(fit,zip(F,F[1:])):
        out.append(pts@t[0][:,:2].T+t[0][:,2]-pts if t else pts*np.nan)
    return np.array(out)

def cost_map(R,S,matrices,ratio,shift,weak):
    h,w=R[0].shape
    a=np.stack([descriptor(x) for x in R])
    b=np.stack([descriptor(cv.warpAffine(x,M,(w,h),borderMode=cv.BORDER_REFLECT)) for x,M in zip(S,matrices)])
    cost=np.clip(1-a@b.T,0,2)
    delta=abs(np.arange(len(S))[None,:]-(np.arange(len(R))[:,None]*ratio+shift))
    return cost+np.minimum(delta,100)*(.00001 if weak else .00007)

def proxy(f,wh):
    frames=[]
    for a in decode(f,*wh,gray=True):
        frames.append(a)
        if len(frames)>600:raise ValueError('Trim to one shot of up to 600 frames')
    if len(frames)<5:raise ValueError('Need at least five frames')
    return frames

def size(ref):
    w=min(640,ref['w'])
    return w,round(ref['h']*w/ref['w'])

def full(m,ref,src,wh):
    def scale(x,y):
        return np.array([[x,0,(x-1)/2],[0,y,(y-1)/2],[0,0,1.]])
    w,h=wh
    return (scale(ref['w']/w,ref['h']/h)@np.vstack([m,[0,0,1]])@scale(w/src['w'],h/src['h']))[:2]

def solve(files,meta,tick,locked=False):
    ref,src=meta;wh=size(ref);w,h=wh
    if h>1300:raise ValueError('Use a less extreme aspect ratio')
    R,S=[proxy(f,wh) for f in files]
    n,m=len(R),len(S)
    for info,count in zip(meta,[n,m]):
        if info['frames'] and info['frames']!=count:raise ValueError('Frame count mismatch')
    ratio=float(Fraction(src['fps'])/Fraction(ref['fps']))
    if locked and (n!=m or ratio!=1):raise ValueError("Frame lock requires equal frame counts and rates")
    check=np.stack([descriptor(x) for x in R[::3]])@np.stack([descriptor(x) for x in S[::3]]).T
    inverted=bool(np.median(-check.min(1))>np.median(check.max(1))+.15)
    original_box=rect(S)
    if inverted:S=[255-x for x in S]
    edge_proxy=bool(np.median(np.abs(check).max(1))<.5)
    if edge_proxy:
        def structure(x):
            x=cv.GaussianBlur(x,(5,5),1.1)
            m=cv.magnitude(cv.Sobel(x,cv.CV_32F,1,0),cv.Sobel(x,cv.CV_32F,0,1))
            return cv.GaussianBlur(np.clip((m-12)*4,0,255).astype('uint8'),(5,5),1.)
        blanks=[x.max()<10 for x in R]
        R=list(POOL.map(structure,R));S=list(POOL.map(structure,S))
    tick('Measuring motion',.12)
    F,G=[list(POOL.map(features,x)) for x in (R,S)]
    u,v=motion(F,w,h),motion(G,w,h)
    scores={}
    for k in range(-min(n//2,48),min(m//2,48)+1):
        i=np.arange(len(u));j=np.rint(i*ratio+k).astype(int)
        ok=(j>=0)&(j<len(v))
        err=abs(u[i[ok]]-v[j[ok]]*ratio).mean((1,2))
        if np.isfinite(err).sum()>=max(3,len(u)//3):scores[k]=float(np.nanmedian(err))
    shift=min(scores,key=lambda k:(round(scores[k],3),abs(k))) if scores else 0
    weak=not scores or np.nanmedian(list(scores.values()))<scores[shift]*1.1+.04
    if weak:shift=0
    tick('Finding real frames',.38)
    seed=[int(np.clip(round(i*ratio+shift),0,m-1)) for i in range(n)]
    fitted=list(POOL.map(fit,[(G[seed[i]],F[i]) for i in range(0,n,max(1,n//32))]))
    mats=[a[0] for a in fitted if a]
    if len(mats)<3:mats=[np.eye(2,3)]
    anchor=np.median(mats,axis=0)
    identity=np.eye(2,3)
    C=cost_map(R,S,[anchor]*m,ratio,shift,weak)
    raw=cost_map(R,S,[identity]*m,ratio,shift,weak)
    if np.median(raw.min(1))<np.median(C.min(1)):C=raw
    for iteration in range(2):
        indices=list(range(n)) if locked else path(C)
        pairs=list(POOL.map(fit,[(G[j],F[i]) for i,j in enumerate(indices)]))
        missing=[i for i,x in enumerate(pairs) if x is None]
        for i,t in zip(missing,POOL.map(fallback,[(S[indices[i]],R[i]) for i in missing])):pairs[i]=t

        if sum(x is not None for x in pairs)<max(3,n//4):raise ValueError('Alignment is underconstrained')
        smooth=[]
        for i in range(n):
            group=[x[0] for x in pairs[max(0,i-3):i+4] if x]
            smooth.append(np.median(group,axis=0) if group else anchor)
        if not iteration:
            closest=[smooth[int(np.argmin(abs(np.array(indices)-j)))] for j in range(m)]
            C2=cost_map(R,S,closest,ratio,shift,weak)
            if np.median(C2.min(1))<np.median(C.min(1)):C=C2
    tick('Checking geometry',.68)
    box=rect(R);sbox=original_box
    best={}
    for i,j in enumerate(indices):
        if j not in best or C[i,j]<C[best[j],j]:best[j]=i
    rows=[];film=[]
    for i,j in enumerate(indices):
        flags=[];M=smooth[i];err=None
        black=blanks[i] if edge_proxy else R[i].max()<10
        if black and locked:flags.append("DARK");black=False
        if black:flags.append('BLACK')
        if best[j]!=i and not black:flags.append('HOLD')
        if i and j>indices[i-1]+1:flags.append('SKIP')
        if j in (0,m-1) and best[j]!=i:flags.append('LIMIT')
        if pairs[i] and not black:
            own,a,b=pairs[i]
            def residual(t):return np.linalg.norm(a@t[:,:2].T+t[:,2]-b,axis=1)
            def median(t):return np.median(residual(t))
            if median(M)>max(.18,median(own)*1.5) and np.linalg.norm(own[:,2]-M[:,2])<8:M=own
            err=float(np.percentile(residual(M),95)*1080/h)
            if err>2.5:flags.append('DRIFT')
        elif not black:flags.append('NO_FIT')
        if C[i,j]>.25:flags.append('WEAK')
        if j and cv.absdiff(S[j],S[j-1]).mean()<.35:flags.append('REPEAT?')
        l,t,r,b=box
        corners=np.float64([[l,t],[r-1,t],[l,b-1],[r-1,b-1]])
        inv=cv.invertAffineTransform(M)
        x,y=(corners@inv[:,:2].T+inv[:,2]).T
        gaps=[max(0,round(value*factor)) for value,factor in zip([sbox[0]-x.min(),x.max()-sbox[2]+1,sbox[1]-y.min(),y.max()-sbox[3]+1],[ref['w']/w]*2+[ref['h']/h]*2)]
        if max(gaps)>1 and not black:flags.append('EDGE')
        A=full(M,ref,src,wh)
        rows.append(dict(ref_frame=i,tc=tc(ref,i),src_frame=j,method='BLACK' if black else 'HOLD' if 'HOLD' in flags else 'DIRECT',
          scale_x=round(float(np.linalg.norm(A[:,0])),6),scale_y=round(float(np.linalg.norm(A[:,1])),6),offset_x=round(float(A[0,2]),3),offset_y=round(float(A[1,2]),3),
          rotation=round(math.degrees(math.atan2(A[1,0],A[0,0])),4),fit_p95_1080=round(err,3) if err is not None else None,
          left=gaps[0],right=gaps[1],top=gaps[2],bottom=gaps[3],flags=' '.join(flags)))
        film.append(A.tolist())
    return dict(locked=locked,rows=rows,affines=film,ref_count=n,take_count=m,unused=sorted(set(range(m))-set(indices)),offset=indices[0]-best[indices[0]],motion_offset=shift,weak_motion=bool(weak),proxy=wh,plate_box=box,take_box=sbox,inverted_proxy=inverted,edge_proxy=edge_proxy)

def encoder(dest,w,h,rate,master=None):
    options=['-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart']
    if master:
        options=['-c:v','prores_ks','-profile:v','3','-pix_fmt','yuv422p10le']
        if master['tc']:options+=['-timecode',master['tc']]
        for key,value in zip(['-color_primaries','-color_trc','-colorspace'],master['color']):
            if value not in ('unknown','unspecified'):options+=[key,value]
        if master['color']==['unknown']*3:options+=['-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709']
    return sp.Popen(FF+['-n','-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','bgr48le' if master else 'bgr24',
        '-r',rate,'-i','-','-an',*options,'-threads','4',str(dest)],stdin=sp.PIPE)

def write_map(out,result):
    with open(out/'map.csv','w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(result['rows'][0]))
        writer.writeheader();writer.writerows(result['rows'])

def render(files,meta,result,out,tick,qc=False):
    ref,src=meta;w,h=ref['w'],ref['h'];rate=ref['fps'];n=result['ref_count']
    pw,ph=result['proxy'];ph=ph//2*2
    readers=[decode(f,d['w'],d['h']) for f,d in zip(files,meta)]
    writers=[]
    try:
        for name,width,height,master in [('overlay.mp4',pw*3,ph+54,None),('blend.mp4',w,h,None),('matched.mov',w,h,ref)]:
            if master and qc:break
            writers.append(encoder(out/name,width,height,rate,master))
        cur=-1
        L,T,R,B=result['plate_box'];lw,lh=result['proxy']
        l,t,r,b=[round(x*k) for x,k in zip([L,T,R,B],[w/lw,h/lh,w/lw,h/lh])]
        for i,(row,M) in enumerate(zip(result['rows'],result['affines'])):
            plate=next(readers[0]);j=row['src_frame']
            while cur<j:
                take=next(readers[1]);cur+=1
            img=cv.warpAffine(take,np.array(M),(w,h),flags=cv.INTER_LANCZOS4)
            img[:t]=0;img[b:]=0;img[:,:l]=0;img[:,r:]=0
            if row['method']=='BLACK':img.fill(0)
            if not qc:writers[2].stdin.write(img.tobytes())
            blend=cv.addWeighted(plate,.5,img,.5,0)
            writers[1].stdin.write(cv.convertScaleAbs(blend,alpha=1/257).tobytes())
            a,z=[cv.convertScaleAbs(cv.resize(x,(pw,ph),interpolation=cv.INTER_AREA),alpha=1/257) for x in [plate,img]]
            diff=cv.absdiff(a,z)
            canvas=np.zeros((ph+54,pw*3,3),np.uint8)
            canvas[:ph]=np.hstack((a,z,cv.add(diff,diff)))
            for k,label in enumerate(['PLATE','MATCH','DIFFERENCE x2']):
                cv.putText(canvas,label,(pw*k+12,ph+21),cv.FONT_HERSHEY_SIMPLEX,.52,(210,215,225),1,cv.LINE_AA)
            cv.putText(canvas,f"REF {i:04}   {row['tc']}    TAKE {j:04}    {row['method']}   {row['flags']}",(12,ph+44),cv.FONT_HERSHEY_SIMPLEX,.55,(63,128,250) if row['flags'] else (134,235,121),1,cv.LINE_AA)
            writers[0].stdin.write(canvas.tobytes())
            if i%5==0:tick('Rendering QC' if qc else 'Rendering ProRes',.05+.8*i/n)
        for wr in writers:wr.stdin.close()
        for wr in writers:
            if wr.wait():raise ValueError('Encoder failed')
    finally:
        for r in readers:r.close()
        for wr in writers:
            if wr.poll() is None:wr.kill();wr.wait()
    tick('Verifying outputs',.89)
    run(FF+['-n','-i',out/'overlay.mp4','-c:v','libvpx','-deadline','realtime','-cpu-used','6','-b:v','5M','-threads','4',out/'preview.webm'])
    for wr in writers:
        file=Path(wr.args[-1]);data=probe(file)
        if data['frames']!=n or data['fps']!=rate:raise ValueError('Frame count or rate mismatch')
        if file.suffix=='.mov':
            if (w,h,ref['tc'])!=(data['w'],data['h'],data['tc']):raise ValueError('Raster or timecode mismatch')
            run(FF+['-i',file,'-map','0:v','-f','null','-'])
    return verify(files[0],out,meta,result,qc)

def verify(plate,out,meta,result,qc):
    values=[]
    if not qc:
        wh=tuple(result['proxy']);a=decode(plate,*wh,gray=True);b=decode(out/'matched.mov',*wh,gray=True)
        def error(pair):
            x,y=pair
            if result['edge_proxy']:
                x,y=[cv.GaussianBlur(cv.Canny(z,40,100),(5,5),1) for z in (x,y)]
            elif result['inverted_proxy']:y=255-y
            z=fit((features(x),features(y)))
            if z is None:z=fallback((x,y))
            if z is None:return None
            return round(float(np.median(np.linalg.norm(z[1]-z[2],axis=1)))*1080/wh[1],4)
        for row,err in zip(result['rows'],POOL.map(error,zip(a,b))):
            row['output_median_1080']=err
            if err is not None:values.append(err)
            if err is None or err>2.5:row['flags']=(row['flags']+' '+('UNVERIFIED' if err is None else 'RESIDUAL')).strip()
    stats=dict(verified_frames=len(values),total=result['ref_count'])
    if values:stats.update(mean=float(np.mean(values)),median=float(np.median(values)),p95=float(np.percentile(values,95)),maximum=float(max(values)))
    write_map(out,result)
    return stats
