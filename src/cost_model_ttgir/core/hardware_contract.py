"""Explicit gfx936 execution-domain contract.

The cost model historically used one ``service_capacity`` function for both
front-end issue and back-end completion.  That conflated independent SIMD
issue lanes with CU/device shared services.  This module keeps the target
facts and the scope rules in one place so TTGIR and native replay use the same
hardware semantics.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class HardwareContract:
    arch: str = "gfx936"
    wave_size: int = 64
    simd_per_cu: int = 4
    compute_units: int = 80
    max_waves_per_cu: int = 40
    max_threads_per_cu: int = 2560
    max_threads_per_workgroup: int = 1024  # gfx936 HSA Workgroup Max Size
    lds_bytes_per_workgroup: int | None = None  # no separate verified limit in the frozen profile
    lds_bytes_per_cu: int = 65536
    l2_bytes: int = 8388608
    vgpr_words_per_cu: int = 196608
    max_blocks_per_cu: int = 32  # GPU7 witnessed single-wave CTA occupancy scenario.
    allocation_granule_vgpr: int = 4
    timer_unit: str = 'clock64_timer_tick'
    cycle_equivalence_proven: bool = False
    # gfx936 is ISA major 9: vmcnt is six bits, while lgkmcnt is four bits.
    # These are encoding limits, not claims about the number of requests a
    # kernel should issue; the scheduler keeps older requests explicitly.
    counter_limits: tuple = (('vmem', 63), ('lgkm', 15), ('expcnt', 7))

    def validate(self):
        if self.arch != "gfx936":
            raise ValueError("This hardware contract is currently pinned to gfx936")
        if self.wave_size != 64 or self.simd_per_cu != 4:
            raise ValueError("gfx936 contract requires Wave64 and four SIMD issue lanes")
        if self.max_threads_per_cu != self.max_waves_per_cu * self.wave_size:
            raise ValueError("Thread and wave residency limits disagree")
        if any(value <= 0 for value in (self.compute_units, self.max_waves_per_cu,
                                        self.max_threads_per_workgroup, self.lds_bytes_per_cu,
                                        self.vgpr_words_per_cu)):
            raise ValueError("Hardware capacities must be positive")
        if self.lds_bytes_per_workgroup is not None and not 0 < self.lds_bytes_per_workgroup <= self.lds_bytes_per_cu:
            raise ValueError('Invalid LDS allocation limit for one workgroup')
        if self.timer_unit != 'clock64_timer_tick':
            raise ValueError("Calibration clock domain must remain explicit")
        return self

    @classmethod
    def from_device(cls, device):
        """Build a contract from the frozen device profile.

        Only fields already present in the profile are consumed.  Missing
        fields retain the pinned gfx936 defaults instead of being inferred
        from operator timings.
        """
        data = dict(device or {})
        return cls(
            arch=str(data.get("gcnArchName", "gfx936")).split(":", 1)[0],
            wave_size=int(data.get("wave_size", 64)),
            simd_per_cu=int(data.get("simd_per_cu", 4)),
            compute_units=int(data.get("compute_units", data.get("multi_processor_count", 80))),
            max_waves_per_cu=int(data.get("max_waves_per_cu", 40)),
            max_threads_per_cu=int(data.get("max_threads_per_cu", 2560)),
            max_threads_per_workgroup=int(data.get('max_threads_per_workgroup', data.get('max_workgroup_size', 1024))),
            lds_bytes_per_workgroup=(int(data['lds_bytes_per_workgroup'])
                                     if data.get('lds_bytes_per_workgroup') is not None else None),
            lds_bytes_per_cu=int(data.get("lds_bytes_per_cu", data.get("lds_bytes", 65536))),
            l2_bytes=int(data.get("l2_bytes", 8388608)),
            vgpr_words_per_cu=int(data.get("vgpr_words_per_cu", 196608)),
            max_blocks_per_cu=int(data.get("max_blocks_per_cu", cls.max_blocks_per_cu)),
            allocation_granule_vgpr=int(data.get("allocation_granule_vgpr", 4)),
        ).validate()

    def issue_capacity(self, resource, active_waves):
        """Front-end issue capacity for one CTA on the four SIMD lanes."""
        if resource in {"VALU", "SALU", "SFU", "MATRIX", "VMEM", "LGKM"}:
            return max(1.0, min(float(active_waves), float(self.simd_per_cu)))
        return 1.0

    def counter_limit(self, counter):
        return dict(self.counter_limits).get(counter)

    def service_capacity(self, resource, active_waves):
        """Back-end service capacity at the resource's physical scope."""
        if resource in {"VALU", "SALU", "SFU", "MATRIX", "VMEM", "LGKM"}:
            return self.issue_capacity(resource, active_waves)
        # LDS transactions, atomics, synchronization and memory channels are
        # shared services.  Their issue admission is modeled separately by
        # LGKM/VMEM; completion must not be divided by four SIMD lanes.
        if resource == "LDS_MEMORY" or resource == "LDS_ATOMIC_SHARED":
            return 1.0
        if resource == "SYNC" or resource.startswith("MEMORY_"):
            return 1.0
        return 1.0

    def _allocated_vgprs(self, resource):
        vgpr = max(1, int(resource.get('vgpr', 0)))
        granule = self.allocation_granule_vgpr
        return (vgpr + granule - 1) // granule * granule

    @property
    def workgroup_lds_ceiling(self):
        return self.lds_bytes_per_workgroup or self.lds_bytes_per_cu

    def occupancy(self, resource):
        vgpr = self._allocated_vgprs(resource)
        waves = max(1, int(resource.get("num_waves", 1)))
        limits = [self.max_blocks_per_cu,
                  self.max_waves_per_cu // waves,
                  self.vgpr_words_per_cu // (vgpr * waves * self.wave_size)]
        shared = int(resource.get("shared_bytes", 0))
        if shared:
            limits.append(self.lds_bytes_per_cu // shared)
        return max(0, int(min(limits)))

    def balanced_occupancy(self, resource):
        """Residency of the balanced SIMD slot scenario used by TTGIR.

        Resident vector registers occupy one SIMD's file for the life of a
        wave. Unused fragments from different files cannot fit another wave.
        The source pressure is still a pre-allocation estimate.
        """
        vgpr = self._allocated_vgprs(resource)
        per_simd = self.vgpr_words_per_cu // self.simd_per_cu
        slots = min(self.max_waves_per_cu // self.simd_per_cu, per_simd // (vgpr * self.wave_size))
        waves = max(1, int(resource.get('num_waves', 1)))
        return min(self.occupancy(resource), self.simd_per_cu * slots // waves)

    def estimated_resident_ctas(self, resource):
        """Pressure sensitivity using the existing packed and unpacked facts."""
        return tuple(self.balanced_occupancy(dict(resource, vgpr=resource[field]))
                     for field in ('vgpr_upper', 'vgpr_lower'))

    def single_cta_vgpr_capacity(self, waves):
        """Per-wave VGPR budget when the fullest SIMD holds this CTA."""
        wave_slots = (max(1, waves) + self.simd_per_cu - 1) // self.simd_per_cu
        words_per_wave = self.vgpr_words_per_cu // (self.simd_per_cu * wave_slots * self.wave_size)
        return min(GFX936_PACKED_VGPR_ADDRESSABLE, words_per_wave)


GFX936 = HardwareContract().validate()

# Architectural ordinary vector register namespace, independently verified
# with the DTK gfx936 assembler (v255 legal; v256 rejected). This is not
# the CU-wide register file size and does not constrain native parse facts.
GFX936_PACKED_VGPR_ADDRESSABLE = 256
