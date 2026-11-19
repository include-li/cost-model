"""Native loop facts from encoding and scalar arithmetic, not winner labels."""
from dataclasses import replace
import random
from types import SimpleNamespace
import unittest

from cost_model_mix.models.native.extract import parse_assembly, Instruction
from cost_model_mix.models.native.cfg import build_cfg
from cost_model_mix.native_recurrence import induction_instruction, affine_repetitions, _native_count, _source_count
from cost_model_mix.native_expansion import physical_multiblock_count, regular_loop
from cost_model_mix.core.machine import native_flow, wave_transactions
from cost_model_mix.core.algebra import Work,Schedule,work_totals


def loop(initial='0',update='s_addk_i32 s0, 1',compare='s_cmpk_lt_i32 s0, 3',multi=False):
    middle='s_branch .LBB0_2\n.LBB0_2:\n' if multi else ''
    return f'''.LBB0_0:
 s_movk_i32 s0, {initial}
 s_branch .LBB0_1
.LBB0_1:
 v_add_f32 v0, v0, v1
 {middle}{update}
 {compare}
 s_cbranch_scc1 .LBB0_1
.LBB0_3:
 s_endpgm
'''


class NativeLoopFacts(unittest.TestCase):
    def test_sopk_encoding_keeps_signed_and_unsigned_immediates_distinct(self):
        for opcode,operand,expected in (('s_movk_i32','0xffff','s0, -1'),
            ('s_addk_i32','0xffe0','s0, s0, -32'),
            ('s_cmpk_lt_i32','0xffe0','s0, -32'),
            ('s_cmpk_lt_u32','0xffe0','s0, 65504')):
            original=Instruction(0,opcode,'s0, '+operand,'entry')
            normalized=induction_instruction(original)
            self.assertEqual(normalized.operands,expected)
            self.assertEqual(original.opcode,opcode)
        inst=Instruction(0,'s_addk_i32','s0, 0x10000','entry')
        self.assertIs(induction_instruction(inst),inst)

    def test_addk_has_implicit_old_destination_and_scc_dependencies(self):
        instructions,_,_=parse_assembly('s_addk_i32 s7, 0x400',[])
        self.assertIn('s7',instructions[0].uses)
        self.assertEqual(set(instructions[0].defs),{'s7','scc'})

    def test_physical_sopk_loops_and_negative_movk_initialization(self):
        for text,expected in ((loop(),3),(loop(multi=True),3),
            (loop(initial='0xffe0',update='s_add_i32 s0, s0, 32',compare='s_cmpk_lt_u32 s0, 0x1be0',multi=True),224)):
            instructions,_,_=parse_assembly(text,[]);cfg=build_cfg(instructions)
            natural=cfg.loop_carried[0]
            count=_native_count(cfg,natural) if len(natural['blocks'])==1 else physical_multiblock_count(cfg,natural)
            self.assertEqual(count,expected)

    def test_same_count_source_occurrences_are_consistent_not_ambiguous(self):
        instructions,_,_=parse_assembly(loop(multi=True),[])
        instructions=[replace(inst,loop_weight=3,source_location=('source.py',7,1)) for inst in instructions]
        cfg=build_cfg(instructions);natural=cfg.loop_carried[0]
        self.assertTrue(regular_loop(cfg,natural))
        first={'source_location':('source.py',7,1),'trip_count':3}
        kernel=SimpleNamespace(loops=[first,dict(first)])
        self.assertEqual(_source_count(kernel,cfg,natural),3)
        for count in (None,4):
            kernel.loops[1]=dict(first,trip_count=count)
            self.assertIsNone(_source_count(kernel,cfg,natural))

    def test_source_weighting_requires_consensus_of_all_compatible_rows(self):
        text='.file 1 "source.py"\n.loc 1 7 1\n'+loop()
        first={'source_location':('source.py',7,1),'trip_count':3}
        for other,expected in ((3,3),(4,1),(None,1)):
            instructions,_,_=parse_assembly(text,[first,dict(first,trip_count=other)])
            cfg=build_cfg(instructions);natural=cfg.loop_carried[0]
            self.assertEqual({inst.loop_weight for block in natural['blocks'] for inst in cfg.blocks[block].instructions},{expected})

    def test_closed_form_matches_independent_instruction_by_instruction_reference(self):
        rng=random.Random(19)
        for _ in range(2048):
            initial=rng.randrange(-20,21);bound=rng.randrange(-20,21)
            step=rng.choice((-4,-3,-2,-1,1,2,3,4));relation=rng.choice(('eq','lg','lt','le','gt','ge'))
            signedness=rng.choice(('i','u'));lo,hi=(-(1<<31),(1<<31)-1) if signedness=='i' else (0,(1<<32)-1)
            value=initial;expected=None
            for count in range(1,65):
                value+=step
                if not lo<=value<=hi or not lo<=bound<=hi:break
                predicate={'eq':value==bound,'lg':value!=bound,'lt':value<bound,'le':value<=bound,'gt':value>bound,'ge':value>=bound}[relation]
                if not predicate:expected=count;break
            self.assertEqual(affine_repetitions(initial,step,bound,relation,signedness),expected,
                             (initial,step,bound,relation,signedness))

    def test_large_proved_loop_is_not_an_analysis_iteration_budget(self):
        self.assertEqual(affine_repetitions(0,1,10**9,'lt'),10**9)
        self.assertIsNone(affine_repetitions((1<<31)-2,2,(1<<31)-1,'lt'))
        self.assertIsNone(affine_repetitions(0,2,7,'lg'))

    def test_native_loop_exports_a_register_used_only_after_exit(self):
        text = """s_mov_b32 s0, 0
.LBB0_1:
 v_mov_b32 v4, v0
 s_add_i32 s0, s0, 1
 s_cmp_lt_i32 s0, 2
 s_cbranch_scc1 .LBB0_1
.LBB0_2:
 v_add_f32 v6, v4, v1
 s_endpgm
"""
        instructions, _, _ = parse_assembly(text, [])
        cfg = build_cfg(instructions)
        natural, = cfg.loop_carried
        count = _native_count(cfg, natural)
        self.assertEqual(count, 2)

        def work(block):
            return [Work(100. if inst.opcode == 'v_mov_b32' else 2., inputs=inst.uses,
                         outputs=inst.defs, in_order=True, gate=inst.kind == 'control')
                    for inst in cfg.blocks[block].instructions]

        model = Schedule().run(native_flow(cfg, {natural['header']: (natural, count)}, work))
        explicit = Schedule().run(work(0) + work(natural['header']) * count + work(cfg.topological[-1]))
        self.assertEqual(model.values['v6'], explicit.values['v6'])
        self.assertEqual(model.finish, explicit.finish)

    def test_wave_geometry_is_not_averaged_before_pricing(self):
        queries = []
        def topology(width, store, active, lines, **_):
            queries.append((active, lines))
            return {'factor': 1. if lines == 1 else 4.}
        cal = SimpleNamespace(topology=topology, device={'wave_size': 64})
        inst = SimpleNamespace(kind='vmem_load', opcode='buffer_load_dword', width=4)
        waves = [{'active_lanes': 8, 'lines': 1}, {'active_lanes': 64, 'lines': 16},
                 {'active_lanes': 0, 'lines': 0}]
        self.assertEqual(wave_transactions(cal, inst, waves, 2, 'HBM'), (5., 4., 17 * 64))
        self.assertEqual(queries, [(8, 1), (64, 16)])
        self.assertEqual(wave_transactions(cal, inst, waves, 3, 'HBM'), (6., 4., 17 * 64))

    def test_nested_native_loops_are_one_compact_recursive_transfer(self):
        text='''s_mov_b32 s0, 0
.LBB0_1:
 s_mov_b32 s1, 0
 s_branch .LBB0_2
.LBB0_2:
 v_fmac_f32 v0,v1,v2
 s_add_i32 s1,s1,1
 s_cmp_lt_i32 s1,64
 s_cbranch_scc1 .LBB0_2
.LBB0_3:
 s_add_i32 s0,s0,1
 s_cmp_lt_i32 s0,8
 s_cbranch_scc1 .LBB0_1
.LBB0_4:
 s_endpgm
'''
        instructions,_,_=parse_assembly(text,[]);cfg=build_cfg(instructions)
        loops={}
        for natural in cfg.loop_carried:
            count=_native_count(cfg,natural) if len(natural['blocks'])==1 else physical_multiblock_count(cfg,natural)
            self.assertIsNotNone(count)
            loops[natural['header']]=(natural,count)
        self.assertEqual(sorted(count for _,count in loops.values()),[8,64])
        visited=[]
        def block_work(block):
            visited.append(block)
            return [Work(4. if inst.opcode=='v_fmac_f32' else 0.,
                         {'VALU':1.} if inst.opcode=='v_fmac_f32' else {},inst.uses,inst.defs,
                         in_order=True,gate=inst.kind=='control') for inst in cfg.blocks[block].instructions]
        nodes=native_flow(cfg,loops,block_work)
        self.assertEqual(len(visited),len(set(visited)))
        self.assertEqual(work_totals(nodes)['VALU'],8*64)
        self.assertEqual(max(Schedule().run(nodes).finish.values()),8*64*4)


if __name__=='__main__':
    unittest.main()
