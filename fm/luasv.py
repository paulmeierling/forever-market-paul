"""Read WoW SavedVariables files (Lua table literals) into Python. Stdlib only.

Tables with keys 1..n become lists; anything else becomes a dict (integer keys stay ints).
"""
import re

_TOKEN = re.compile(r'''
    (?P<ws>\s+|--\[\[.*?\]\]|--[^\n]*)
  | (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
  | (?P<num>-?(?:0x[0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?))
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>[{}\[\]=,;])
''', re.S | re.X)

_ESC = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\', '"': '"', "'": "'", 'a': '\a', 'b': '\b', 'f': '\f', 'v': '\v', '\n': '\n'}


def _unescape(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c != '\\':
            out.append(c); i += 1; continue
        n = s[i + 1]
        if n.isdigit():
            m = re.match(r'\d{1,3}', s[i + 1:])
            out.append(chr(int(m.group()))); i += 1 + len(m.group())
        else:
            out.append(_ESC.get(n, n)); i += 2
    return ''.join(out)


def _tokens(text):
    pos = 0
    for m in _TOKEN.finditer(text):
        if m.start() != pos:
            raise ValueError(f'unexpected text at {pos}: {text[pos:pos + 30]!r}')
        pos = m.end()
        kind = m.lastgroup
        if kind == 'ws':
            continue
        v = m.group()
        if kind == 'str':
            yield 'v', _unescape(v[1:-1])
        elif kind == 'num':
            yield 'v', (int(v, 16) if v.lower().startswith(('0x', '-0x')) else (float(v) if any(c in v for c in '.eE') else int(v)))
        elif kind == 'name':
            if v == 'true':
                yield 'v', True
            elif v == 'false':
                yield 'v', False
            elif v == 'nil':
                yield 'v', None
            else:
                yield 'name', v
        else:
            yield 'op', v
    if pos != len(text):
        raise ValueError(f'unexpected text at {pos}')


class _P:
    def __init__(self, text):
        self.t = list(_tokens(text))
        self.i = 0

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else (None, None)

    def take(self):
        tok = self.t[self.i]; self.i += 1
        return tok

    def expect(self, op):
        k, v = self.take()
        if (k, v) != ('op', op):
            raise ValueError(f'expected {op}, got {v!r}')

    def value(self):
        k, v = self.peek()
        if k == 'op' and v == '{':
            return self.table()
        k, v = self.take()
        if k != 'v':
            raise ValueError(f'unexpected {v!r}')
        return v

    def table(self):
        self.expect('{')
        arr, d = [], {}
        while True:
            k, v = self.peek()
            if k == 'op' and v == '}':
                self.take(); break
            if k == 'op' and v == '[':
                self.take(); key = self.value(); self.expect(']'); self.expect('='); d[key] = self.value()
            elif k == 'name' and self.peek(1) == ('op', '='):
                self.take(); self.take(); d[v] = self.value()
            else:
                arr.append(self.value())
            k, v = self.peek()
            if k == 'op' and v in (',', ';'):
                self.take()
        if arr and not d:
            return arr
        for i, x in enumerate(arr, 1):
            d[i] = x
        if d and all(isinstance(k, int) for k in d) and sorted(d) == list(range(1, len(d) + 1)):
            return [d[i] for i in range(1, len(d) + 1)]
        return d


def loads(text):
    """Parse 'Name = value' assignments; returns {Name: value}."""
    p, out = _P(text), {}
    while p.i < len(p.t):
        k, name = p.take()
        if k != 'name':
            raise ValueError(f'expected a variable name, got {name!r}')
        p.expect('=')
        out[name] = p.value()
    return out


def load(path):
    with open(path, encoding='utf8', errors='replace') as f:
        return loads(f.read())
