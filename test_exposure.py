import unittest
from pathlib import Path
import numpy as np
import demo, workflow
from exposure import action,framing
import align as a

class Exposure(unittest.TestCase):
    def test_geometry(self):
        m=dict(w=960,h=540)
        r=dict(proxy=[960,540],plate_box=[0,0,960,540],take_box=[0,0,960,540],affines=[[[1,0,12],[0,1,0]],[[1,0,-12],[0,1,0]]])
        self.assertTrue(1.03<framing(m,r,m)<1.04)
        r['affines'][0][0][2]=300
        self.assertIsNone(framing(m,r,m))
    def test_pipeline(self):
        d=demo.sample()
        f=workflow.load(d/'inputs.json')
        self.assertRaises(ValueError,workflow.act,d.name,['analyze','lock'])
        other=d/'shift.mov'
        a.run(a.FF+['-i',f[0],'-vf','crop=944:532:10:2,scale=960:540','-c:v','prores_ks','-profile:v','3','-threads','4',other])
        locked=workflow.create([f[0],other])
        result=workflow.act(locked.name,['analyze','lock'])
        self.assertTrue(result['measurements']['locked'])
        self.assertTrue(all(x['ref_frame']==x['src_frame'] for x in workflow.load(locked/'alignment.json')['rows']))
        for cmd in ('analyze','render','verify'):workflow.act(d.name,[cmd])
        info=action(d.name,['inspect'])['info']
        self.assertTrue(1<info['zoom']<1.1)
        result=action(d.name,['render'])
        self.assertEqual(result['output']['tc'],'01:00:00:00')
        self.assertEqual(result['output']['frames'],72)
        self.assertRaises(ValueError,action,d.name,['render','twos','crop','-'])
        self.assertFalse(action(d.name,['review','Fixture only'])['clearance'])
        print(d.name,locked.name,info)

if __name__=='__main__':unittest.main()
