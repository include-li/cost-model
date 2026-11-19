"""Independent condition composition; no nearest geometry or policy mixing."""
from types import SimpleNamespace
import unittest

from cost_model_mix.core.hardware import Bandwidth, Hardware
from cost_model_mix.models.native.calibration import Price
from cost_model_mix.models.ttgir.safety import InputError


def completion(width=2,path='global',state='HBM',policy='default',value=500):
    return dict(width_bytes=width,path=path,state=state,policy=policy,address_mode='offen',
                method='dependent_delta_chain',median=value)


class Tables:
    def __init__(self,latencies):self.latencies=latencies
    def rows(self,name,**conditions):
        if name.endswith('issue_summary.csv'):return [{'issue_interval_cycles':2}]
        if name.endswith('load_latency.csv'):
            return [row for row in self.latencies if all(str(row.get(k))==str(v) for k,v in conditions.items())]
        return []
    def number(self,row,key):return float(row[key])


class MemoryPriceConditions(unittest.TestCase):
    def price(self,rows,width=1,cache='HBM',policy='default'):
        return Hardware(Tables(rows),'isa').vmem('global_load_ubyte',width,cache,policy=policy)

    def test_lds_admission_and_completion_do_not_share_a_port(self):
        rows = Tables([])
        rows.lds = lambda *_: Price(40., 4., 'LGKM', 'independent', service_interval=24.)
        price = Hardware(rows, 'isa').lds('ds_read_b128', 16)
        self.assertEqual((price.resource, price.interval), ('LGKM', 4.))
        self.assertEqual((price.service_resource, price.service_interval), ('LDS_MEMORY', 24.))

    def test_backing_channel_is_not_a_same_width_stream_alias(self):
        rate = Bandwidth(Tables([]))
        rate.ticks_per_ns = 2.
        narrow = {'GBps': 20., 'instruction': 'global_load_dword'}
        wide = {'GBps': 40., 'instruction': 'global_load_dwordx4'}
        rate.peaks = {('load', 'HBM'): wide}
        rate.conditions = {('load', 'HBM', narrow['instruction']): narrow,
                           ('load', 'HBM', wide['instruction']): wide}
        for opcode in ('buffer_load_dword', 'buffer_load_dwordx4', narrow['instruction']):
            _, ticks, proof = rate.bound(64, 'load', 'HBM', 10, opcode, full_packets=True)
            self.assertEqual(ticks, 32.)
            self.assertEqual(proof['channel_condition'], 'independent_byte_service_reference')
            self.assertEqual(proof['opcode_condition_matched'], opcode == narrow['instruction'])
        self.assertEqual(proof['sustained_single_width_scenario_ticks'], 32.)

    def test_missing_byte_completion_uses_the_same_path_subword_class(self):
        price=self.price([completion(value=500),completion(value=510)])
        self.assertEqual(price.latency,510)
        self.assertEqual(price.interval,2)
        self.assertEqual(price.evidence,'mechanism_derived')
        self.assertIn('not an exact-width measurement',price.notes)

    def test_exact_width_wins_over_a_family_estimate(self):
        price=self.price([completion(width=1,value=450),completion(value=510)])
        self.assertEqual(price.latency,450)
        self.assertEqual(price.evidence,'measured')

    def test_l2_default_does_not_masquerade_as_glc(self):
        price=self.price([completion(width=1,state='L2',policy='glc',value=250),
                          completion(width=1,value=500)],cache='L2')
        self.assertEqual(price.latency,500)
        self.assertIn('HBM completion upper bound',price.notes)

    def test_missing_path_policy_and_non_subword_classes_remain_gaps(self):
        for rows,width,policy in (([completion(path='buffer')],1,'default'),
                                  ([completion(policy='glc')],1,'default'),
                                  ([completion()],4,'default')):
            with self.assertRaises(InputError):self.price(rows,width=width,policy=policy)


if __name__=='__main__':
    unittest.main()
