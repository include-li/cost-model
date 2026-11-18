"""Shared scalar equations for exact known operands; no data priors here."""
import math
import operator


_BINARY={
    'addi':operator.add,'subi':operator.sub,'muli':operator.mul,
    'divsi':lambda x,y:math.trunc(x/y),'divui':operator.floordiv,
    'ceildivsi':lambda x,y:-(-x//y),'ceildivui':lambda x,y:-(-x//y),
    'remsi':lambda x,y:x-math.trunc(x/y)*y,'remui':operator.mod,
    'andi':lambda x,y:int(x)&int(y),'ori':lambda x,y:int(x)|int(y),
    'xori':lambda x,y:int(x)^int(y),'shli':lambda x,y:int(x)<<int(y),
    'shrui':lambda x,y:int(x)>>int(y),'shrsi':lambda x,y:int(x)>>int(y),
    'minsi':min,'minui':min,'maxsi':max,'maxui':max,
    'addf':operator.add,'subf':operator.sub,'mulf':operator.mul,'divf':operator.truediv,
    'maxnumf':max,'minnumf':min,
}


def binary_literal(opcode,left,right):
    equation=_BINARY.get(opcode.removeprefix('arith.'))
    if equation is None:return None
    try:return equation(left,right)
    except (ArithmeticError,ValueError,TypeError):return None


def comparison_literal(predicate,left,right,bits=None):
    if bits is not None and type(left) in (int,bool) and type(right) in (int,bool):
        mask=(1<<bits)-1;left=int(left)&mask;right=int(right)&mask
        if predicate.startswith('s'):
            sign=1<<(bits-1)
            left=left-(1<<bits) if left&sign else left
            right=right-(1<<bits) if right&sign else right
    if predicate in ('eq','oeq','ueq'):return int(left==right)
    if predicate in ('ne','one','une'):return int(left!=right)
    if predicate.endswith('lt'):return int(left<right)
    if predicate.endswith('le'):return int(left<=right)
    if predicate.endswith('gt'):return int(left>right)
    if predicate.endswith('ge'):return int(left>=right)
    return None
