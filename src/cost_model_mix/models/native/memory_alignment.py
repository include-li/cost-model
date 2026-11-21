"""Compiler debug-location attribution of LLVM lane geometry to native memory.

ISA scheduling/unrolling need not preserve the textual LLVM access order.
Native opcode kind/width/return semantics + actual source location form a
static compatibility key. Missing/incompatible debug evidence stays explicit;
no operator name, filename winner hint or timing is used to pick a lane map.
"""
from collections import defaultdict
import re


def access_key(kind,width,returns=False):
    return (kind,width,bool(returns)) if kind in ('atomic','lds_atomic') else (kind,width)


def native_key(instruction):
    returned='rtn' in instruction.opcode or instruction.kind=='atomic' and bool(re.search(r'\bglc\b',instruction.operands))
    return access_key(instruction.kind,instruction.width,returned)


class MemoryGeometryIndex:
    def __init__(self,geometries):
        self.by_key=defaultdict(list);self.by_source=defaultdict(list);self.known_kind_source=set();self.cursor=defaultdict(int)
        self.execution_by_source={}
        for geometry in geometries:
            if 'kind' not in geometry:continue
            if geometry['kind']=='execution_scope':
                self.execution_by_source[tuple(geometry.get('llvm_debug_location',()))]=geometry;continue
            key=access_key(geometry['kind'],geometry['width'],geometry.get('returns_value',False))
            self.by_key[key].append(geometry)
            source=tuple(geometry.get('llvm_debug_location',()))
            if source and source[0]:
                self.by_source[key,source].append(geometry)
                self.known_kind_source.add(geometry['kind'])

    @staticmethod
    def bound(sequence):
        fields=('waves','base','width','kind','returns_value','lds_lane_offsets','unknown_control','issued_waves','address_ranges','packet_domains')
        first=sequence[0]
        if all(all(row.get(field)==first.get(field) for field in fields) for row in sequence):return first
        result=dict(first);count=max(len(row.get('waves',())) for row in sequence)
        waves=[]
        for wave in range(count):
            rows=[row['waves'][wave] for row in sequence if wave<len(row.get('waves',()))]
            output={key:max(row.get(key,0) for row in rows) for key in
                    ('active_lanes','lines','phase32_lines','groups','unknown_lanes','unknown_control_lanes','known_active_lanes')}
            waves.append(output)
        result['waves']=waves
        result['issued_waves']=max(row.get('issued_waves',sum(w.get('active_lanes',0)>0 for w in row.get('waves',()))) for row in sequence)
        result['unknown_control']=True
        if any(row.get('packet_domains') != first.get('packet_domains') for row in sequence):
            result.pop('packet_domains', None)
        if len({row.get('base') for row in sequence})>1:result['base']=''
        result.pop('lds_lane_offsets',None)
        result['attribution_bound']=True
        result['address_ranges_complete']=False
        result.pop('address_ranges',None)
        return result

    def match_execution(self,instruction):
        # Scalar instructions are not predicated by EXEC. Leave SALU/control,
        # waits and barriers in the wave-level PC/front-end model unchanged.
        if instruction.kind in ('salu','control','wait','barrier','instrumentation') or instruction.opcode.startswith('s_'):return None
        source=tuple(instruction.source_location)
        return self.execution_by_source.get(source) if source and source[0] else None

    def match(self,instruction):
        key=native_key(instruction);source=tuple(instruction.source_location)
        # A raw/structured buffer intrinsic carries a resource descriptor and
        # bounds semantics. A gfx9 GLOBAL instruction cannot implement that
        # MUBUF address mode. Ordinary pointer accesses remain eligible for
        # buffer lowering; the implication is deliberately one-way.
        def compatible(rows):
            if getattr(instruction, 'opcode', '').startswith('global_'):
                return [row for row in rows if not row.get('requires_buffer_resource')]
            return rows
        sequence=compatible(self.by_source.get((key,source),[])) if source and source[0] else []
        if sequence:
            row=self.bound(sequence)
            return row,{'method':'compiler_source_compatible_geometry_bound' if row.get('attribution_bound') else 'compiler_source_location_kind_width','llvm_source_location':list(source),'compatible_source_access_count':len(sequence),
                        'occurrence_cycle_assumption':False,'reason':'Exact source-compatible geometry, or its explicit feasible envelope; no instruction-order cycling.'}
        if source and source[0] and instruction.kind in self.known_kind_source:
            return None,{'method':'unresolved_compiler_source_geometry','native_source_location':list(source),'reason':'No LLVM lane access of the same native kind/width/return semantics at this actual source location. Do not use an unrelated access only because its opcode width matches.'}
        sequence=compatible(self.by_key.get(key,[]))
        if sequence:
            return self.bound(sequence),{'method':'unattributed_geometry_bound','reason':'Source attribution unavailable; retain all compatible geometries as a bound, never choose a textual occurrence.'}
        return None,{'method':'no_compatible_lane_access','reason':'No same-kind/width LLVM access; native operation remains in the hardware model with the explicitly disclosed scene.'}
