import unittest
from types import SimpleNamespace
from cost_model_ttgir.models.stream_cost import Phase,resident_stream
from cost_model_ttgir.models.memory_service import MemoryService,Traffic
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.predicate_support import TRUE,FALSE,event,binary
from cost_model_ttgir.models.memory_geometry import merge_domain_geometry


class FiniteStreamContract(unittest.TestCase):
    def test_residency_is_released_at_completion(self):
        phase=Phase(100.,{'VALU':10.})
        self.assertEqual(resident_stream([phase],3,1),300.)
        self.assertEqual(resident_stream([phase],3,2),200.)
        self.assertEqual(resident_stream([phase],3,3),120.)

    def test_independent_phase_resources_overlap_between_resident_ctas(self):
        phases=[Phase(100.,{'VMEM':10.}),Phase(40.,{'VALU':40.})]
        self.assertEqual(resident_stream(phases,2,1),280.)
        self.assertEqual(resident_stream(phases,2,2),180.)

    def test_boolean_support_keeps_equality_and_complements_without_probabilities(self):
        a=event(('payload',1));b=event(('payload',2))
        not_a=binary('arith.xori',a,event(TRUE))
        self.assertEqual(binary('arith.andi',a,not_a),event(FALSE))
        self.assertEqual(binary('arith.ori',a,not_a),event(TRUE))
        self.assertEqual(binary('arith.andi',a,a),a)
        self.assertEqual(binary('arith.andi',a,b)[0],1.)


class MemoryChannelContract(unittest.TestCase):
    def test_mixed_width_points_use_the_channel_ceiling_with_disclosed_scenarios(self):
        tables={'buffer_global/multiwave_summary.csv':[
            dict(per_wave_total_ticks_per_request='20',per_wave_total_ticks_per_request_ns_calibrated='10')
        ],'global_cache_lds/current/global_bandwidth.csv':[
            dict(op='load',level='L2',instruction='global_load_dword',GBps_median='2'),
            dict(op='load',level='L2',instruction='global_load_dwordx4',GBps_median='8'),
            dict(op='store',level='HBM',instruction='global_store_dword',GBps_median='4'),
            dict(op='store',level='HBM',instruction='global_store_dwordx4',GBps_median='2')
        ]}
        calibration=SimpleNamespace(rows=lambda name:tables[name],number=lambda row,key:float(row[key]) if key in row else None)
        contract=MemoryService(calibration)
        narrow=contract.bound(64,'load','L2',2,'global_load_dword')
        wide=contract.bound(64,'load','L2',2,'global_load_dwordx4')
        # A width-conditioned rate is measured on a sustained pure stream of
        # one width. A real kernel mixes widths, so the knowable channel point
        # is the measured physical ceiling for both; the slower same-width
        # sustained-stream condition stays disclosed, never silently erased.
        self.assertEqual((narrow[1],wide[1]),(32.,32.))
        self.assertTrue(narrow[2]['opcode_condition_matched'])
        self.assertEqual(narrow[2]['sustained_single_width_scenario_ticks'],96.)
        self.assertEqual(wide[2]['sustained_single_width_scenario_ticks'],0.)
        # The measured store ordering is allowed to reverse; width itself is
        # neither a reward nor a penalty parameter in the mixed-width point.
        self.assertEqual(contract.bound(64,'store','L2',2,'global_store_dword')[1],
                         contract.bound(64,'store','L2',2,'global_store_dwordx4')[1])
        unknown=contract.bound(64,'load','L2',2,'global_load_short')
        self.assertEqual(unknown[1],32.)
        self.assertFalse(unknown[2]['opcode_condition_matched'])
        self.assertIn('bound only',unknown[2]['contract'])

    def test_access_absent_from_a_launch_class_has_zero_population(self):
        row=dict(kind='vmem_load',width=4,static_access_id='source-site',base='p',
                 waves=[dict(active_lanes=64,lines=4,phase32_lines=4)])
        merged=merge_domain_geometry([([row],.5,0),([],.5,1)])
        self.assertEqual(len(merged),1)
        self.assertEqual(merged[0]['waves'][0]['active_lanes'],32)
        self.assertEqual(merged[0]['waves'][0]['lines'],2)
        self.assertEqual(merged[0]['issued_waves'],.5)

    def calibration(self,clock=True):
        tables={'buffer_global/multiwave_summary.csv':[
            dict(per_wave_total_ticks_per_request='20',per_wave_total_ticks_per_request_ns_calibrated='10')
        ] if clock else [],'global_cache_lds/current/global_bandwidth.csv':[
            dict(op='load',level='L2',instruction='global_load_dwordx4',GBps_median='4')
        ]}
        return SimpleNamespace(rows=lambda name:tables[name],number=lambda row,key:float(row[key]) if key in row else None)

    def test_service_units_use_calibrated_timer_columns(self):
        contract=MemoryService(self.calibration())
        resource,ticks,proof=contract.bound(64,'load','L2',2)
        self.assertEqual((resource,ticks),('MEMORY_L2',64.))
        self.assertEqual(proof['calibrated_timer_ticks_per_ns'],2.)

    def test_missing_clock_calibration_does_not_invent_a_frequency(self):
        self.assertIsNone(MemoryService(self.calibration(False)).bound(64,'load','L2',2))

    def test_load_lines_are_unioned_before_channel_service(self):
        traffic=Traffic(alignment=64)
        traffic.add([Expr(0),Expr(4),Expr(0)],[True,True,True],4)
        self.assertEqual(traffic.quantity,64)
        traffic.add([Expr(64)],[True],4)
        self.assertEqual(traffic.quantity,128)

