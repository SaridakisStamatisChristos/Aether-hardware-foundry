"""Validated unsigned, fixed-width SSA DAG and semantics-preserving rewrites."""
import re
from collections import Counter
from host.circuit import Circuit, Node, OPS

BINARY = {s: f for s, f in OPS.values()}
COMMUTATIVE = {'+', '*', '&', '|', '^'}


def refs(node):
    if node.op in ('input', 'const'):
        return ()
    if node.op in ('~', '<<', '>>'):
        return node.args[:1]
    return node.args


def validate(c):
    if not isinstance(c, Circuit) or type(c.width) is not int or not 1 <= c.width <= 64:
        raise ValueError('invalid IR width or type')
    if (type(c.inputs) is not tuple or len(c.inputs) > 16 or
        any(not isinstance(n, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,31}', n) for n in c.inputs) or
        tuple(sorted(set(c.inputs))) != c.inputs):
        raise ValueError('invalid IR inputs')
    if (type(c.nodes) is not tuple or not 1 <= len(c.nodes) <= 256 or
        type(c.output) is not int or not 0 <= c.output < len(c.nodes)):
        raise ValueError('invalid IR nodes/output')
    for i, n in enumerate(c.nodes):
        if not isinstance(n, Node) or type(n.args) is not tuple or not isinstance(n.op, str):
            raise ValueError('invalid node')
        arity = 1 if n.op in ('input', 'const', '~') else 2 if n.op in BINARY or n.op in ('<<', '>>') else 0
        if not arity or len(n.args) != arity:
            raise ValueError('invalid opcode or arity')
        if n.op == 'input' and n.args[0] not in c.inputs:
            raise ValueError('undeclared input')
        if n.op == 'const' and (type(n.args[0]) is not int or not 0 <= n.args[0] <= c.mask):
            raise ValueError('invalid constant')
        if n.op in ('<<', '>>') and (type(n.args[1]) is not int or not 0 <= n.args[1] < c.width):
            raise ValueError('invalid shift')
        if any(type(r) is not int or not 0 <= r < i for r in refs(n)):
            raise ValueError('invalid SSA reference')
    return c


def optimize(c):
    """Constant folding, identities, strength reduction, CSE, dead-node removal.

    Keep original port contract even when a port becomes unused.
    """
    validate(c)
    nodes, seen, remap = [], {}, []
    mask = c.mask
    def emit(op, *args):
        if op in COMMUTATIVE:
            args = tuple(sorted(args))
        n = Node(op, args)
        if n not in seen:
            seen[n] = len(nodes)
            nodes.append(n)
        return seen[n]
    def const(x):
        return emit('const', x & mask)
    def value(i):
        n = nodes[i]
        return n.args[0] if n.op == 'const' else None
    for n in c.nodes:
        op = n.op
        if op in ('input', 'const'):
            out = emit(op, *n.args)
        else:
            a = remap[n.args[0]]
            va = value(a)
            if op == '~':
                out = const(~va) if va is not None else nodes[a].args[0] if nodes[a].op == '~' else emit(op, a)
            elif op in ('<<', '>>'):
                k = n.args[1]
                out = a if k == 0 else const(va << k if op == '<<' else va >> k) if va is not None else emit(op, a, k)
            else:
                b = remap[n.args[1]]
                vb = value(b)
                if va is not None and vb is not None:
                    out = const(BINARY[op](va, vb))
                elif a == b and op in ('-', '^'):
                    out = const(0)
                elif a == b and op in ('&', '|'):
                    out = a
                elif op in ('+', '|', '^') and (va == 0 or vb == 0):
                    out = b if va == 0 else a
                elif op == '-' and vb == 0:
                    out = a
                elif op in ('*', '&') and (va == 0 or vb == 0):
                    out = const(0)
                elif op == '&' and (va == mask or vb == mask):
                    out = b if va == mask else a
                elif op == '|' and (va == mask or vb == mask):
                    out = const(mask)
                elif op == '*' and (va == 1 or vb == 1):
                    out = b if va == 1 else a
                elif op == '*':
                    k, operand = (va, b) if va is not None else (vb, a)
                    out = emit('<<', operand, k.bit_length()-1) if k is not None and k > 1 and k & (k-1) == 0 else emit(op, a, b)
                else:
                    out = emit(op, a, b)
        remap.append(out)
    root = remap[c.output]
    live = {root}
    for i in range(root, -1, -1):
        if i in live:
            live.update(refs(nodes[i]))
    compact, mapping = [], {}
    for i, n in enumerate(nodes):
        if i not in live:
            continue
        mapping[i] = len(compact)
        args = tuple(mapping[r] for r in refs(n))
        if n.op in ('input', 'const'):
            args = n.args
        elif n.op in ('<<', '>>'):
            args += n.args[1:]
        compact.append(Node(n.op, args))
    return validate(Circuit(c.width, c.inputs, tuple(compact), mapping[root]))


def metrics(c):
    """Structural counts, not LUT estimates or physical timing."""
    validate(c)
    depths, counts = [], Counter()
    for n in c.nodes:
        counts[n.op] += 1
        depths.append(0 if not refs(n) else 1 + max(depths[r] for r in refs(n)))
    return {'nodes': len(c.nodes), 'operators': sum(v for k,v in counts.items() if k not in ('input','const')),
            'logic_depth': depths[c.output], 'operation_counts': dict(sorted(counts.items()))}
