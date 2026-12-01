from types import SimpleNamespace
import unittest
from cost_model_ttgir.models.selection_bounds import region_lower


class ServiceEnvelopeTests(unittest.TestCase):
    def bound(self,grid=40,units=8,resident=2,savings=None,tail_saving=0):
        model=SimpleNamespace(_service_capacity=lambda family,context:4)
        region=SimpleNamespace(resource_demand={'VALU':400.},critical_latency=100.,
            eliminable_demand=savings or {},eliminable_latency=tail_saving)
        context=SimpleNamespace(grid_shape=(grid,),grid_estimate=grid,
            active_compute_units_estimate=units,resident_blocks=resident)
        return region_lower(model,region,context,650.)

    def test_port_work_and_residency_are_independent_necessary_bounds(self):
        lower,proof=self.bound()
        self.assertEqual(lower,500.)
        self.assertEqual(proof['dependency_lifetime_lower'],300.)
        self.assertEqual(proof['resource_work_lower'],500.)

    def test_only_explicit_source_savings_reduce_resource_work(self):
        lower,proof=self.bound(savings={'VALU':200},tail_saving=20)
        self.assertEqual(lower,250.)
        self.assertEqual(proof['dependency_lifetime_lower'],240.)

    def test_partial_launch_never_divides_a_cta_dependency_by_machine_cus(self):
        lower,proof=self.bound(grid=3,units=3)
        self.assertEqual(lower,100.)
        self.assertEqual(proof['CTAs_on_completion_CU'],1)
        self.assertFalse(proof['statistical_confidence_interval'])
