"""Exact coordinate addresses, independently reusable from the current mask."""
from collections import OrderedDict
from .ttgir_ir import Pointer
from .runtime_facts import address_form


MAX_COORDINATES=131072
MAX_MAPS=64


class AddressTemplate:
    def __init__(self,origin):self.origin=origin;self.coordinates={}


def address_template(hw,op,typ,pointers):
    facts=getattr(hw,'runtime_facts',None)
    if facts is None:return None
    forms=[address_form(hw.eval,v,facts) for v in pointers if v is not None]
    if not forms or any(value is None for value in forms):return None
    shift=sum(value[1] for value in forms)
    key=(op.uid,tuple(value[0] for value in forms),typ.shape,typ.element,typ.layout,hw.eval.grid)
    maps=getattr(facts,'address_maps',None)
    if maps is None:
        maps=OrderedDict();facts.address_maps=maps;facts.address_coordinate_count=0
    if key not in maps:
        maps[key]=AddressTemplate(shift)
        while len(maps)>MAX_MAPS:
            _,old=maps.popitem(last=False);facts.address_coordinate_count-=len(old.coordinates)
    else:maps.move_to_end(key)
    return maps[key],shift,facts


def lookup(template,coordinate):
    entry,shift,facts=template
    value=entry.coordinates.get(coordinate)
    if value is None:return None
    delta=shift-entry.origin
    return value if not delta else Pointer(value.base,value.offset.plus(delta),value.element_bytes,value.address_space)


def remember(template,coordinate,value):
    if not isinstance(value,Pointer):return
    entry,shift,facts=template
    if coordinate in entry.coordinates or facts.address_coordinate_count>=MAX_COORDINATES:return
    delta=entry.origin-shift
    entry.coordinates[coordinate]=value if not delta else Pointer(value.base,value.offset.plus(delta),value.element_bytes,value.address_space)
    facts.address_coordinate_count+=1
