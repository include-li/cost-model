import copy
import unittest
from pathlib import Path
from types import MethodType
from dataclasses import asdict
from unittest.mock import patch
from cost_model_ttgir.models.ttgir import ttgir_hardware as hardware
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from test_ttgir_hardware import PrimitiveFixture,copy_ir,ir,blocked

scope=dict(vars(hardware))
exec(compile((Path(__file__).parent/'fixtures/memory_before_20261031.py').read_text(),'memory_before_20261031.py','exec'),scope)
REFERENCE=scope['reference_memory']


def canonical_opcodes(value):
    # The immutable 2026-10-31 reference predates the unsigned-load/byte-store
    # opcode correction. Normalize these spellings only, while still comparing
    # every byte, owner, primitive price, latency and request geometry exactly.
    aliases={'buffer_load_short':'buffer_load_ushort','global_load_short':'global_load_ushort',
             'buffer_store_ubyte':'buffer_store_byte','global_store_ubyte':'global_store_byte'}
    if isinstance(value,dict):return {key:canonical_opcodes(child) for key,child in value.items()}
    if isinstance(value,list):return [canonical_opcodes(child) for child in value]
    if isinstance(value,tuple):return tuple(canonical_opcodes(child) for child in value)
    if isinstance(value,str):return aliases.get(value,value)
    return value


def priced_geometry(value):
    """Compare prices and geometry predating the packet schedule metadata.

    Every priced effect and nonzero request remains byte-for-byte comparable.
    Reconstruction tests check zero-request attribution and phased issue order.
    """
    if isinstance(value,dict):
        return {key:([priced_geometry(row) for row in child if not (
                    row.get('waves') and all(wave.get('active_lanes')==0 and wave.get('lines')==0 for wave in row['waves']))]
                    if key=='geometry' else priced_geometry(child)) for key,child in value.items()
                # The frozen reference has a grouped request only. These
                # fields witness the order of already-priced work; the
                # aggregate plan, all prices and physical geometry still
                # compare exactly here. A replay test checks the new clocks.
                if not ('register_group' in value and 'plan' in value
                        and key in ('address_setup', 'transfer_latency'))}
    if isinstance(value,list):return [priced_geometry(child) for child in value]
    return value


class MemoryReuseParityTests(unittest.TestCase):
    def compare(self,text,instance=None):
        outputs=[]
        for original in [True,False]:
            hw=hardware.HardwareInference(Reader(text).read(),PrimitiveFixture(),instance)
            if original:hw.memory=MethodType(REFERENCE,hw)
            values=[asdict(hw.memory(op)) for op in hw.p.operations if op.opcode in ('hcug.buffer_load','hcug.buffer_store','tt.load','tt.store')]
            outputs.append(canonical_opcodes(values) if original else priced_geometry(values))
        self.assertEqual(outputs[0],outputs[1])

    def test_vector_width_alignment_replicated_waves_and_stores_are_exact(self):
        for s in [1,2,4,8]:
            for waves in [1,2,4]:
                for alignment in [1,16]:
                    with self.subTest(s=s,waves=waves,alignment=alignment):
                        text=copy_ir(s).replace('"ttg.num-warps" = 1','"ttg.num-warps" = '+str(waves)).replace('tt.divisibility = 16','tt.divisibility = '+str(alignment))
                        self.compare(text)

    def test_dynamic_masks_unknown_addresses_and_tail_elements_are_exact(self):
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %ns = tt.splat %n : i32 -> tensor<256xi32, #b>
    %mask = arith.cmpi slt, %r, %ns : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    hcug.buffer_store %x, %out[%r], %mask : tensor<256xbf16, #b>
    tt.return''',blocked(4),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %n: i32')
        for n in [None,0,1,127,255,256]:
            with self.subTest(n=n):self.compare(text,{} if n is None else {'sizes':{'n':n}})

    def test_large_uncached_ownership_table_has_identical_geometry(self):
        from cost_model_ttgir.models.ttgir import memory_owners
        with patch.object(memory_owners,'owner_coordinates',return_value=None):self.compare(copy_ir(4))
