from pathlib import Path
import tempfile,unittest
from cost_model_mix.storage import write_json,digest
from cost_model_mix.primitive_ranges import RawPrimitiveRanges

class PrimitiveRawRangeTests(unittest.TestCase):
    def registry(self,root,text):
        p=root/'raw.csv';p.write_text(text)
        m=root/'manifest.json';write_json(m,{'independent_of_operator_timings':True,'records':[{'original':'/independent/probe.csv','frozen':str(p),'sha256':digest(p)}]})
        return RawPrimitiveRanges(m),p
    def test_count_settings_not_pooled_as_noise(self):
        with tempfile.TemporaryDirectory() as d:
            r,p=self.registry(Path(d),'opcode,metric,streams,waves,rounds,measured_ticks,control_ticks,effective_ticks\nv_add_u32,dependent_normalized,1,1,128,4196,100,4096\nv_add_u32,dependent_normalized,1,1,256,8292,100,8192\n')
            result=r.describe('/independent/probe.csv:operand_scene=register');self.assertEqual(len(result['domains']),2)
            self.assertEqual([x['point'] for x in result['domains']],[4.,4.]);self.assertTrue(all(x['low']==x['high'] for x in result['domains']))
    def test_source_hash_drift_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r,p=self.registry(Path(d),'opcode,metric,streams,waves,rounds,measured_ticks,control_ticks,effective_ticks\n')
            p.write_text('changed')
            with self.assertRaises(ValueError):r.describe('/independent/probe.csv')
    def test_negative_delta_is_visible_not_clipped(self):
        with tempfile.TemporaryDirectory() as d:
            r,p=self.registry(Path(d),'opcode,metric,streams,waves,rounds,measured_ticks,control_ticks,effective_ticks\nv_add_u32,dependent_normalized,1,1,128,10,20,-10\n')
            x=r.describe('/independent/probe.csv')['domains'][0];self.assertLess(x['low'],0);self.assertFalse(x['positive'])
    def test_missing_source_remains_missing(self):
        with tempfile.TemporaryDirectory() as d:
            r,p=self.registry(Path(d),'opcode,metric,streams,waves,rounds,measured_ticks,control_ticks,effective_ticks\n')
            self.assertIsNone(r.describe('/unrecorded/other.csv'))
