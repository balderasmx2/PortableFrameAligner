import unittest
import demo
from workflow import load,act
import align as core
from pathlib import Path

class Alignment(unittest.TestCase):
    def test_conform(self):
        d=demo.sample()
        def call(*args):return act(d.name,list(args))
        files=load(d/'inputs.json')
        order=load(Path(files[0]).parent/'truth.json')
        initial=list(map(core.sha,files))
        s=call('analyze')['measurements']
        self.assertEqual(s['holds'],[0,1,22,47,70,71])
        self.assertEqual(len(s['unused']),2)
        for r in load(d/'alignment.json')['rows']:
            if r['ref_frame'] in order:self.assertEqual(order[r['src_frame']],r['ref_frame'])
        self.assertRaises(ValueError,call,'review','Premature')
        call('render')
        v=call('verify')['verify']
        self.assertEqual(v['verified_frames'],72)
        self.assertLess(v['p95'],2.5)
        self.assertEqual(initial,list(map(core.sha,files)))
        self.assertFalse(call('review','Fixture test only. No clearance.')['clearance'])
        self.assertRaises(ValueError,call,'review','Second review')
        print('Test case',d.name,v)
if __name__=='__main__':unittest.main()
