import unittest, subprocess,json
from workflow import load,case
class Compact(unittest.TestCase):
    def test_cli(self):
        def go(*args):
            return subprocess.check_output(['./go',*args],text=True).strip()
        name=subprocess.check_output(['.venv-local/bin/python','-EsB','demo.py'],text=True).strip()
        info=json.loads(go(name,'analyze'))
        self.assertEqual(info['measurements']['holds'],[0,1,22,47,70,71])
        self.assertEqual(info['additional_ranges'],0)
        self.assertTrue(any(g['first']==22 for g in info['ranges']))
        render=json.loads(go(name,'render-check'))
        self.assertTrue(render['checked'])
        self.assertEqual(render['verify']['verified_frames'],72)
        self.assertEqual(info['measurements']['direct_count'],66)
        self.assertEqual(info['measurements']['hold_count'],6)
        invalid=subprocess.run(['./go',name,'review','English findings'],capture_output=True)
        self.assertNotEqual(invalid.returncode,0)
        self.assertNotIn('decision',load(case(name)/'state.json'))
        self.assertFalse(json.loads(go(name,'review','Six holds, inspect F22 and F47 before delivery.'))['clearance'])
        self.assertTrue(load(case(name)/'state.json')['checked'])
        print(name,render['verify'])

    def test_preview(self):
        import demo,workflow
        d=demo.sample()
        workflow.act(d.name,['analyze'])
        result=workflow.act(d.name,['qc-check'])
        self.assertTrue(result['checked'])
        self.assertEqual(result['verify']['verified_frames'],0)
        self.assertIn('no master measured',result['verify']['scope'])
        self.assertFalse((d/'v001'/'matched.mov').exists())
        self.assertIn('Preview only', (d/'v001'/'match.md').read_text())
