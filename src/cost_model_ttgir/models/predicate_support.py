"""Boolean feasibility without a distribution over unavailable tensor data."""
TRUE=('constant',True)
FALSE=('constant',False)


def negate(token):
    if token==TRUE:return FALSE
    if token==FALSE:return TRUE
    if token and token[0]=='not':return token[1]
    return ('not',token)


def combine(op,left,right):
    if op=='arith.xori':
        if left==right:return FALSE
        if left==FALSE:return right
        if right==FALSE:return left
        if left==TRUE:return negate(right)
        if right==TRUE:return negate(left)
        if left==negate(right):return TRUE
        return ('xor',*sorted((left,right),key=repr))
    conjunction=op=='arith.andi'
    identity,annihilator=(TRUE,FALSE) if conjunction else (FALSE,TRUE)
    if left==annihilator or right==annihilator:return annihilator
    if left==identity:return right
    if right==identity or left==right:return left
    if left==negate(right):return annihilator
    key='and' if conjunction else 'or'
    terms=set()
    for token in (left,right):
        terms.update(token[1:] if token and token[0]==key else (token,))
    if any(negate(token) in terms for token in terms):return annihilator
    return (key,*sorted(terms,key=repr))


def event(token):
    return float(token!=FALSE),token


def binary(op,left,right):
    if left is None or right is None:return None
    return event(combine(op,left[1],right[1]))


def exact(value):
    return value is not None and value[1] in (TRUE,FALSE)
