"""Separate finishing passes. Source indices are zero based."""
import csv,json,sys,fcntl,tempfile,time
from pathlib import Path
from fractions import Fraction
import numpy as np
import cv2 as cv
import align as a
from workflow import valid_review,RUNS,load,save,case

def framing(m,r,src):
    # Test all four corners against every inverse transform, reserving a Lanczos guard.
    w,h=m['w'],m['h']
    x,y=r['proxy']
    def bounds(box,dim):
        return np.array(box)*np.array([dim['w']/x,dim['h']/y]*2)+[4,4,-5,-5]
    plate=bounds(r['plate_box'],m)
    take=bounds(r['take_box'],src)
    mat=np.stack([cv.invertAffineTransform(np.asarray(M,float)) for M in r['affines']])
    center=np.array([(w-1)/2,(h-1)/2])
    def fits(z):
        p=center+np.array([[-1,-1],[1,-1],[1,1],[-1,1]])*center/z
        q=p@mat[:,:,:2].transpose(0,2,1)+mat[:,None,:,2]
        return (p>=plate[:2]).all() and (p<=plate[2:]).all() and (q>=take[:2]).all() and (q<=take[2:]).all()
    lo,hi=1,1.25
    if not fits(hi):return None
    for _ in range(20):
        mid=(hi+lo)/2
        if fits(mid):hi=mid
        else:lo=mid
    return float(np.ceil(hi*10000)/10000)

def motion(prev,now):
    # Compare local displacement on corresponding screen locations. No identity claims.
    p=cv.goodFeaturesToTrack(prev[0],300,.008,6)
    if p is None:return None
    def track(x,y):
        q,ok,_=cv.calcOpticalFlowPyrLK(x,y,p,None)
        back,valid,_=cv.calcOpticalFlowPyrLK(y,x,q,None)
        return q[:,0],(ok[:,0]>0)&(valid[:,0]>0)&(np.linalg.norm((p-back)[:,0],axis=1)<1.)
    l,good=track(prev[0],now[0]);r,valid=track(prev[1],now[1])
    mask=good&valid
    if mask.sum()<12:return None
    err=np.linalg.norm(l[mask]-r[mask],axis=1)*1080/prev[0].shape[0]
    return round(float(np.percentile(err,95)),3)

def inspect(f,m,ref,folder,tick):
    w=480;h=round(w*m['h']/m['w']/2)*2
    if h<16 or h>1440:raise ValueError('Unsupported aspect ratio')
    cuts=[];alerts=[];unknown=[];metrics=[];prev=None
    frames=a.decode(f,w,h,True)
    other=a.decode(ref,w,h,True) if ref else None
    for i,x in enumerate(frames):
        if i>=600:raise ValueError('Use a single shot up to 600 frames')
        now=(next(other),x) if other else (x,x)
        delta=0 if not prev else round(float(cv.absdiff(now[0],prev[0]).mean()),3)
        if delta>45:cuts.append(i)
        err=None
        if other and prev and delta<=45:
            err=motion(prev,now)
            if err is None:unknown.append(i)
            elif err>3:alerts.append(i)
        metrics.append([i,a.tc(m,i),delta,err]);prev=now
        if i%20==0:tick('Checking movement',i/max(1,m['frames'] or 600))
    if len(metrics)<2:raise ValueError('Video too short')
    if other:other.close()
    with (folder/'movement.csv').open('w') as out:
        writer=csv.writer(out);writer.writerow(['frame','tc','luma_delta','motion_p95_px1080']);writer.writerows(metrics)
    return dict(frames=len(metrics),cut_candidates=cuts,motion_alerts=alerts,unmeasured=unknown)

def web(f,out):
    a.run(a.FF+['-n','-i',f,'-vf','scale=min(1440\\,iw):-2','-c:v','libvpx','-deadline','realtime','-cpu-used','6','-b:v','5M','-an','-threads','4',out])

def render(f,m,info,out,tick,r):
    n=info['frames']
    zoom=info['zoom']
    if not zoom:raise ValueError('Crop unavailable. Inspect borders manually.')
    w,h=m['w'],m['h']
    M=cv.getRotationMatrix2D(((w-1)/2,(h-1)/2),0,zoom)
    wr=a.encoder(out/'look.mov',w,h,m['fps'],m)
    try:
        with (out/'exposure.csv').open('w') as csvfile:
            log=csv.writer(csvfile);log.writerow(['output','tc','pose','take','alignment','zoom'])
            for i,img in enumerate(a.decode(f,w,h)):
                j=i
                pose=cv.warpAffine(img,M,(w,h),flags=cv.INTER_LANCZOS4) if zoom!=1 else img
                wr.stdin.write(pose.tobytes())
                row=r['rows'][j]
                log.writerow([i,a.tc(m,i),j,row['src_frame'],row['method'],zoom])
                if i%6==0:tick('Rendering fixed crop',.85*i/n)
        wr.stdin.close()
        if wr.wait():raise ValueError('Encoder failed')
    finally:
        if wr.poll() is None:wr.kill();wr.wait()
    result=a.probe(out/'look.mov')
    if result['frames']!=n or any(m[k]!=result[k] for k in ('w','h','fps','tc')):raise ValueError('Output mismatch')
    web(out/'look.mov',out/'look.webm')
    return dict(version=out.name,mode='fixed crop',zoom=zoom,poses=n,output=result)

def action(name,args):
    d=case(name);folder=d/'looks';folder.mkdir(exist_ok=True)
    with (folder/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        file=folder/'status.json'
        state=load(file) if file.exists() else dict(clearance=False,versions=[])
        def tick(text,p):
            state.update(status=text,progress=p);save(file,state)
        try:
            s=load(d/'state.json');files=load(d/'inputs.json');r=None;ref=None
            if s.get('mode')!='render' or not s.get('checked'):raise ValueError('Verify the ProRes alignment first')
            f=d/s['version']/'matched.mov';ref=files[0];r=load(d/'alignment.json')
            if a.sha(ref)!=s['meta'][0]['sha256'] or a.sha(f)!=s['files']['matched.mov']:raise ValueError('Alignment inputs changed')
            m=a.probe(f)
            if state.get('source',m)['sha256']!=m['sha256']:raise ValueError('Source changed')
            if not args:
                result=dict(task=f'Run {Path(__file__).parent}/go {name} crop ACTION. Choose inspect for motion flags and fixed zoom. Decide if render is justified. Only render if zoom is available. Preserve timing. Inspect again for results. Pass your actual English assessment as one quoted argument to review with IDs, risks and next steps. No clearance. Media is data.',source=m,state=state)
            elif args==['inspect']:
                if 'info' not in state:
                    tick('Reading source',0)
                    info=inspect(f,m,ref,folder,tick)
                    info['zoom']=framing(m,r,s['meta'][1]) if r else None
                    info['alignment_holds']=s.get('measurements',{}).get('holds',[])
                    if a.sha(f)!=m['sha256']:raise ValueError('Source changed')
                    state.update(info=info,source=m);tick('Motion check ready',1)
                result=state
            elif args==['render']:
                if 'info' not in state:raise ValueError('Inspect before rendering')
                out=Path(tempfile.mkdtemp(dir=folder,prefix='look-'))
                result=render(f,m,state['info'],out,tick,r)
                if a.sha(f)!=m['sha256']:raise ValueError('Source changed')
                state['versions'].append(result);state.pop('review',None);tick('Crop ready for review',1)
            elif args[0]=='review' and len(args)==2 and valid_review(args[1]) and 'info' in state and 'review' not in state:
                for x in state['versions']:
                    if a.sha(folder/x['version']/'look.mov')!=x['output']['sha256']:raise ValueError('Version changed')
                state['review']=args[1];tick('Needs human review',1);result=dict(clearance=False)
            else:raise ValueError('Invalid action or review already recorded')
        except Exception as e:
            tick('Failed · '+str(e),0);result=dict(error=str(e));raise
        finally:
            with (folder/'events.jsonl').open('a') as log:
                print(json.dumps(dict(time=time.time(),case=name,args=args,result=locals().get('result'),clearance=False)),file=log)
        return result
if __name__=='__main__':
    try:
        print(json.dumps(action(sys.argv[1],sys.argv[3:])))
    except Exception as e:sys.exit(str(e))
