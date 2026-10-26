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

    def match_execution(self,instruction):
        # Scalar instructions are not predicated by EXEC. Leave SALU/control,
        # waits and barriers in the wave-level PC/front-end model unchanged.
        if instruction.kind in ('salu','control','wait','barrier','instrumentation') or instruction.opcode.startswith('s_'):return None
        source=tuple(instruction.source_location)
        return self.execution_by_source.get(source) if source and source[0] else None

    def match(self,instruction):
        key=native_key(instruction);source=tuple(instruction.source_location)
        sequence=self.by_source.get((key,source),[]) if source and source[0] else []
        if sequence:
            cursor_key=('source',key,source);index=self.cursor[cursor_key];self.cursor[cursor_key]+=1
            row=sequence[index%len(sequence)]
            return row,{'method':'compiler_source_location_kind_width','llvm_source_location':list(source),'compatible_source_access_count':len(sequence),
                        'occurrence_cycle_assumption':len(sequence)>1,'reason':'Native instruction scheduling may reorder LLVM occurrences; use actual compiler locations, not global textual zip.'}
        if source and source[0] and instruction.kind in self.known_kind_source:
            return None,{'method':'unresolved_compiler_source_geometry','native_source_location':list(source),'reason':'No LLVM lane access of the same native kind/width/return semantics at this actual source location. Do not use an unrelated access only because its opcode width matches.'}
        sequence=self.by_key.get(key,[])
        if sequence:
            cursor_key=('position',key);index=self.cursor[cursor_key];self.cursor[cursor_key]+=1
            return sequence[index%len(sequence)],{'method':'unproven_order_fallback','reason':'Compiler source location not available; retain the disclosed opcode/width occurrence prior, not exact hardware-address correspondence.'}
        return None,{'method':'no_compatible_lane_access','reason':'No same-kind/width LLVM access; native operation remains in the hardware model with the explicitly disclosed scene.'}
