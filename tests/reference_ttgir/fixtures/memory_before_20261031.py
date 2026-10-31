"""Read-only parity oracle: HardwareInference.memory at model 6f53e31.

Executed only by CPU unit tests with the production primitive fixture globals.
"""
def reference_memory(self,op):
        typ,pointer,mask,store,atomic = self._memory_spec(op)
        ll = self.layout(typ) if typ.shape else LinearLayout((),((),tuple(() for _ in range(6)),tuple(() for _ in range(max(0,self.p.warps.bit_length()-1))),()))
        waves = self.p.warps; registers = ll.extent('register'); ebytes = typ.bytes
        def address(c):
            value = self.eval.evaluate(pointer[0],c)
            if isinstance(value,Pointer) and pointer[1] is not None:
                value = Pointer(value.base,value.offset.plus(self.eval.evaluate(pointer[1],c)),ebytes,value.address_space)
            return value
        def enabled(c,reg,lane,warp):
            # Stores/atomics must suppress duplicate owners. Loads remain
            # available in replicated waves, since consumers still execute.
            if (store or atomic) and not ll.canonical_owner(reg,lane,warp): return False
            m = known(self.eval.evaluate(mask,c)) if mask is not None else 1
            return m != 0
        sample = address(ll.apply())
        is_lds = isinstance(sample,Pointer) and sample.address_space == 3
        base = sample.base if isinstance(sample,Pointer) else ''
        maximum = 1 if atomic else max(1,16//ebytes)
        vector = min(maximum,registers)
        while vector > 1:
            valid = True
            for reg in range(0,registers,vector):
                for warp in range(waves):
                    for lane in range(64):
                        coords = [ll.apply(reg+j,lane,warp) for j in range(vector)]
                        if any(any(x>=n for x,n in zip(c,typ.shape)) for c in coords): continue
                        first = address(coords[0]); active = enabled(coords[0],reg,lane,warp)
                        if not self.mask_constancy.same(mask,coords):valid=False;break
                        if not isinstance(first,Pointer): valid = False; break
                        align = 128 if first.address_space == 3 else self.arguments.get(first.base).alignment if first.base in self.arguments else 1
                        g = math.gcd(align,first.offset.const*ebytes)
                        for _,coef in first.offset.terms: g = math.gcd(g,coef*ebytes)
                        if g < vector*ebytes: valid = False; break
                        for j,c in enumerate(coords[1:],1):
                            p = address(c)
                            if not isinstance(p,Pointer) or p.base != first.base or p.offset != first.offset.plus(j) or enabled(c,reg+j,lane,warp) != active:
                                valid = False; break
                        if not valid: break
                    if not valid: break
                if not valid: break
            if valid: break
            vector //= 2
        width = vector*ebytes; out = Plan(memory_base=base,reads=not store,writes=store or atomic)
        kind = ('lds_' if is_lds else '')+('atomic' if atomic else 'store' if store else 'load')
        if not is_lds and not atomic: kind = 'vmem_'+('store' if store else 'load')
        cache,cache_proof = self.cache_scene(base) if not is_lds else ('L2',{})
        suf = 'b128' if width == 16 else 'b64' if width == 8 else 'b32' if width >= 4 else 'u16' if width == 2 else 'u8'
        if is_lds:
            primitive = ('ds_write_' if store else 'ds_read_')+suf
            if atomic: primitive = 'ds_add_'+('rtn_' if op.results and any(self.uses[v.uid] for v in op.results) else '')+'u32'
        else:
            path = 'buffer' if op.opcode.startswith('hcug.') else 'global'
            primitive = path+('_atomic_add' if atomic else '_store_' if store else '_load_')
            if not atomic: primitive += 'dwordx4' if width == 16 else 'dwordx2' if width == 8 else 'dword' if width >= 4 else 'short' if width == 2 else 'ubyte'
        maximum_latency = 0.; issued_positions = 0; seen_requests = set()
        atomic_requests=[]
        cohort_capable=is_lds and atomic and hasattr(self.cal,'atomic_burst_contract')
        support=self.atomic_address_support(pointer,typ) if cohort_capable else None
        for reg in range(0,registers,vector):
            offsets,active = [],[]; lds_lanes = []; mask_states=[];compile_mask_states=[]
            for warp in range(waves):
                for lane in range(64):
                    c = ll.apply(reg,lane,warp); on = enabled(c,reg,lane,warp) and all(x<n for x,n in zip(c,typ.shape))
                    from .ttgir_masks import status
                    eligible=all(x<n for x,n in zip(c,typ.shape)) and (not (store or atomic) or ll.canonical_owner(reg,lane,warp))
                    mask_states.append(status(self,mask,c,eligible))
                    compile_value=known(self.symbolic.evaluate(mask,c)) if mask is not None else 1
                    compile_mask_states.append('excluded_owner_or_shape' if not eligible else 'unresolved' if compile_value is None else 'known_false' if compile_value==0 else 'known_true')
                    addr = address(c); offset = addr.offset.times(ebytes) if isinstance(addr,Pointer) else None
                    offsets.append(offset); active.append(on)
                    if is_lds:
                        lds_lanes.append({'active':on,'unknown':offset is None,'constant':offset.const if offset else 0,'bank_terms':list(offset.terms) if offset else [],'symbol_group':repr(offset.terms) if offset else '?'})
            request_key = (tuple(offsets),tuple(active))
            if not atomic and request_key in seen_requests: continue
            seen_requests.add(request_key)
            geom = Access(kind,width,base,offsets,active,op.block,str(op.uid),'TTGIR symbolic ownership').geometry()
            geom['source'] = 'TTGIR SSA + LinearLayout hardware coordinates'; geom['register_group'] = reg; geom['vector_elements'] = vector
            from .ttgir_masks import evidence
            geom['mask_evidence']=evidence(mask_states,compile_mask_states)
            geom['unknown_control']=geom['mask_evidence']['bound_context_counts']['unresolved']>0
            if is_lds: geom['lds_lane_offsets'] = lds_lanes
            issued = sum(w['active_lanes'] > 0 for w in geom['waves'])
            if not issued: continue
            if atomic:
                if cohort_capable:
                    atomic_requests.append((issued,tuple(w['active_lanes'] for w in geom['waves'])))
                    out.geometry.append(geom)
                    continue
                returned = bool(op.results and any(self.uses[v.uid] for v in op.results)); operands = 'glc' if returned else ''
                part = self.primitive(primitive,kind,1,width,issued,operands=operands)
            elif is_lds:
                bank = self.cal.phase_conflict(primitive,geom); part = self.primitive(primitive,kind,1,width,issued,conflict=bank['factor']); geom['bank_conflict'] = bank
            else:
                average_active = sum(w['active_lanes'] for w in geom['waves'])/issued
                average_lines = sum(w['lines'] for w in geom['waves'])/issued
                phase_lines = sum(w['phase32_lines'] for w in geom['waves'])/issued
                topo = self.cal.topology(width,store,average_active,average_lines,cache=cache,phase32_lines=phase_lines)
                part = self.primitive(primitive,kind,1,width,issued,cache=cache)
                for resource in part.demand: part.demand[resource] *= topo['factor']
                geom['topology'] = topo; geom['cache_scene'] = {'level':cache,**cache_proof}
            if op.opcode.startswith('hcug.buffer_') and mask is not None:
                # BufferOpsEmitter::fillCommonArgs selects an out-of-bounds
                # offset for masked lanes. This is address-generation work,
                # not another memory transaction. Width/coalescing changes
                # alter the number of such selects. Runtime values remain
                # symbolic when proving an unconditional predicate.
                unconditional = all(known(self.symbolic.evaluate(mask,ll.apply(reg,lane,warp))) == 1 for warp in range(waves) for lane in range(64))
                if not unconditional:
                    predication = self.primitive('v_cndmask_b32','valu',1,waves=issued,notes='Pinned HCU buffer emitter masks byte offsets with a select to the OOB sentinel; one select per vector request.')
                    part = Plan().add(predication).add(part)
                    geom['inferred_buffer_offset_predication'] = True
            # Independent memory requests overlap; retain a single tail plus
            # the issue/drain span, not sum(request latency).
            interval = max((item['price']['interval'] for item in part.lookups),default=0.)
            maximum_latency = max(maximum_latency,part.latency+issued_positions*interval)
            from .ttgir_issue_scope import assign_work
            owners = {wave: 1. for wave, info in enumerate(geom['waves']) if info['active_lanes'] > 0}
            assign_work(part, owners)
            part._issue_scope_ready = True
            issued_positions += 1; out.add(part,serial=False); out.geometry.append(geom)
            out.issue_packets.append({'register_group':reg,'vector_elements':vector,'plan':part})
        if cohort_capable:
            if not atomic_requests:return out
            shapes={counts for _,counts in atomic_requests}
            issued=atomic_requests[0][0];count=len(atomic_requests)
            eligible=(self.p.target=='hip:gfx936' and self.p.wave_size==64 and op.attrs.get('predicate')=='add' and typ.element=='i32' and len(shapes)==1 and
                      all(n in (0,64) for n in atomic_requests[0][1]) and support is not None)
            cohort=self.cal.atomic_burst_contract(primitive,count,issued,support['unique'],scene=support['scene']) if eligible else None
            if cohort is None:
                signature=(op.attrs.get('predicate'),typ.element,tuple(sorted(shapes)),count,support['unique'] if support else None)
                out.unknown['unmatched_LDS_atomic_completion:'+repr(signature)]=1
                out.reason='No condition-matched finite atomic completion/shared-address service contract; drained batch slope is not a completion latency.'
                return out
            out.latency=cohort.completion
            out.demand[cohort.price.resource]=cohort.service_work
            out.lookups.append({'primitive':primitive,'kind':kind,'inferred_instructions_per_wave':count,
                'issued_waves':issued,'price':cohort.price.as_dict(),
                'inference':'TTGIR hardware-class estimate, not observed kernel ISA',
                'notes':'One homogeneous register request cohort; shared-address physical service is CU-scoped.',
                'atomic_burst_contract':{**cohort.proof,'address_support':support}})
            out.reason=cohort.proof['contract']
            return out
        out.latency = maximum_latency
        out.reason = 'Vector width from symbolic consecutive lane-owned addresses, pointer divisibility and equal masks; requests use measured phase/transaction geometry.'
        return out
