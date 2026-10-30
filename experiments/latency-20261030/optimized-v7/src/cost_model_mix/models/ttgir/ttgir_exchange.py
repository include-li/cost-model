"""Source-pinned lane/register bit-permutation decomposition for TTGIR.

Reference: HCU triton/Analysis/Utility.cpp getWarpLayoutConvertDecomposition.
Zero register broadcasts are removed; zero lane bits remain free hardware IDs.
No opcode observations or backend artifact/state is used.
"""
import math
from .safety import InputError


def wave_decomposition(source,destination,bitwidth=32):
    def axes(layout):
        reg=[layout.flatten(v) for v in layout.bases[0] if any(v)]
        lane=[layout.flatten(v) for v in layout.bases[1]]
        return reg,lane
    sr,sl=axes(source);dr,dl=axes(destination)
    nr,nl=max(len(sr),len(dr)),max(len(sl),len(dl))
    s=sr+[0]*(nr-len(sr))+sl+[0]*(nl-len(sl))
    t=dr+[0]*(nr-len(dr))+dl+[0]*(nl-len(dl))
    if any(v and v&(v-1) for v in s+t):
        raise InputError('Non-subpermutation LinearLayout requires full GF(2) exchange decomposition')
    perm=[None]*len(s); used=set(); free_src=[];free_dst=[]
    for i,(a,b) in enumerate(zip(s,t)):
        if not a and not b:perm[i]=i;used.add(i)
        elif not a:free_src.append(i)
        elif not b:free_dst.append(i)
    for i,v in enumerate(s):
        if v:
            targets=[j for j,u in enumerate(t) if u==v and j not in used]
            if len(targets)!=1:raise InputError('Ambiguous or non-surjective lane/register bit mapping')
            perm[i]=targets[0];used.add(targets[0])
    if len(free_src)!=len(free_dst):raise InputError('Unmatched replicated hardware dimensions')
    for i,j in zip(free_src,free_dst):perm[i]=j
    if sorted(perm)!=list(range(len(perm))):raise InputError('Exchange mapping is not a permutation')
    preg=[None]*nr;plane=[None]*nl;mixed=[];visited=set()
    for start in range(len(perm)):
        if start in visited:continue
        current=start;reg_start=lane_start=lane_end=reg_end=None
        while current not in visited:
            visited.add(current);nxt=perm[current]
            if current<nr and nxt<nr:preg[current]=nxt
            elif current>=nr and nxt>=nr:plane[current-nr]=nxt-nr
            elif current<nr:reg_start=current;lane_start=nxt-nr
            else:reg_end=nxt;lane_end=current-nr
            if reg_end is not None:
                if reg_start is None or lane_start is None:raise InputError('Malformed mixed permutation cycle')
                preg[reg_start]=reg_end;plane[lane_end]=lane_start;mixed.append((reg_end,lane_start))
                reg_start=lane_start=lane_end=reg_end=None
            current=nxt
    identity_lane=all(i==j for i,j in enumerate(plane))
    n_pack=min(int(math.log2(max(1,min(32//max(bitwidth,1),4)))),nr-len(mixed))
    n_pack=max(0,n_pack)
    registers=1 << nr
    words=registers/(1 << n_pack)*max(1,math.ceil(bitwidth/32))
    # Source selection uses a 32-bit decomposition for the profitability test.
    # Pure lane-only changes are not the register+lane shuffle pattern, so use
    # a warp-synchronous shared transfer. Two mixed swaps also use shared.
    changed_reg=any(i!=j for i,j in enumerate(preg)) or bool(mixed)
    use_shuffles=changed_reg and len(mixed)<2
    shippable=len(mixed)==1 and identity_lane and (bitwidth>=32 or all(r>=n_pack for r,l in mixed))
    if use_shuffles and shippable:
        algorithm='ship';shuffle_words=.5*words;select_words=1.5*words
    elif use_shuffles:
        algorithm='swap';shuffle_words=(1.-.5**len(mixed))*words if identity_lane else words
        select_words=2*len(mixed)*words
    else:
        algorithm='warp_shared';shuffle_words=select_words=0
    return {'register_bit_count':nr,'lane_bit_count':nl,'permutation':perm,'register_permutation':preg,'lane_permutation':plane,
            'mixed_transpositions':[list(p) for p in mixed],'lane_permutation_identity':identity_lane,'packing_bits':n_pack,
            'packed_words_per_lane':words,'algorithm':algorithm,'shuffle_words_per_lane':shuffle_words,'select_words_per_lane':select_words,
            'source':'pinned HCU Utility.cpp and ConvertLayoutOpToLLVM.cpp Ship/Swap policies'}
