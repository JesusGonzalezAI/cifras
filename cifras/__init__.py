"""cifras: check the numbers of an LLM answer without calling an LLM.

Reviewing an answer with a second model call took about a third of the total time of an agent
turn: one more round trip on almost every question, with 1,500-3,400 reasoning tokens to end up
saying "OK". This module does the same check in plain Python. Every number in the answer must be
present in what the model saw (tool results, the question, instructions) or follow from a simple
calculation between two numbers of the answer itself. If everything adds up, no model call is
needed; if something cannot be explained, the caller falls back to the usual model review, so the
safety net stays and only the cost on the easy cases goes away.

Formats: answers are written in Spanish ("4.858,34 €", "36,14 %") while the data usually arrives as
JSON ("4858.34"). An ambiguous number ("1.046", "1,234") is checked under every possible reading.

Main entry point: :func:`sin_explicar` ("unexplained"), which returns the numbers of the answer
that could not be traced back to the sources.
"""
from __future__ import annotations

import bisect
import re

# What is not a figure to check: dates, times, versions and names that contain digits.
_QUITAR = re.compile(
    r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"          # 30/09/2026, 30/09
    r"|\b\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+)?\b"      # 2026-09-30, with time
    r"|\b\d{1,2}:\d{2}(?::\d{2})?\b"              # 07:30
    r"|\b[A-Za-z]+[-_]?\d[\w.-]*"                 # UM580, M5, Q2, LPDDR5x, gfx1151, v4
    r"|\b\d+[A-Za-z]\w*"                         # 5800X3D, 24GB, 10k
    r"|https?://\S+|`[^`]*`",                      # links and code
    re.I)
_PCT = re.compile(r"\s?%")
_NUM = re.compile(r"(?<![\d.,])[-−]?\d[\d.,]*\d|(?<![\d.,])[-−]?\d")
_MESES = re.compile(r"\b\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
                    r"septiembre|setiembre|octubre|noviembre|diciembre)\b", re.I)

# Things that hide a number that IS in the sources. Applied to the sources only: in the answer,
# reading more numbers would mean doubting too much.
# Attached unit: "2.5s/it", "8.4Gi", "600s", "240W" would be swallowed whole like "24GB" in `_QUITAR`.
_UNIDAD_PEGADA = re.compile(r"(\d)(?=(?:ms|s|min|h|GiB|Gi|GB|TB|MB|KB|kW|W|V|A|mm|cm|GHz|MHz|Hz)\b)")
# Escaped text: a result that dumps JSON as text carries "\n617,14" (and "n617" would be taken as a
# name like "UM580"); a URL glued to JSON would swallow everything up to the next space with `\S+`;
# and a stray backtick would pair with another one a thousand characters later. In the sources,
# whatever sits between backticks is data.
_ESCAPE = re.compile(r"\\+[nrt\"/]")
_URL_FUENTE = re.compile(r"https?://[^\s\"'<>\\]+")


# Exact unit conversion (cm <-> mm, MHz <-> GHz, bytes <-> TB/TiB): "9,96 x 3,25 x 7,49 cm" explains
# "99,6×32,5×74,9 mm" and `"available_bytes": 2303910346752` explains "2,30 TB" (not "2,10 TB":
# those are TiB).
_UDS = {"mm": ("l", 1), "cm": ("l", 10), "mhz": ("f", 1e6), "ghz": ("f", 1e9),
        "mb": ("b", 1e6), "gb": ("b", 1e9), "tb": ("b", 1e12),
        "mib": ("b", 2**20), "gib": ("b", 2**30), "tib": ("b", 2**40)}
_UD_DETRAS = re.compile(r"(?:\s*[×x]\s*\d[\d.,]*)*\s*(mm|cm|MHz|GHz|MB|GB|TB|MiB|GiB|TiB)\b", re.I)
_BYTES = re.compile(r'"\w*bytes"\s*:\s*(\d+)')
# A `calc` list without spaces: "[2452,379]" would be read as one number (2452,379).
_LISTA = re.compile(r"\[[-+\d.,eE\s]*\]")


def _limpiar_fuente(t: str) -> str:
    t = _URL_FUENTE.sub(" ", _ESCAPE.sub(" ", t)).replace("`", " ")
    t = _LISTA.sub(lambda m: m.group().replace(",", ", "), t)
    return _UNIDAD_PEGADA.sub(r"\1 ", t)


def _lecturas(tok: str) -> list[tuple[float, int]]:
    """Possible values of a written number and their decimals (for the tolerance)."""
    neg = tok.startswith(("-", "−"))
    t = tok.lstrip("-−")
    out: list[tuple[float, int]] = []

    def add(s: str, dec_sep: str | None):
        try:
            if dec_sep is None:
                v, d = float(s.replace(".", "").replace(",", "")), 0
            else:
                ent, _, frac = s.rpartition(dec_sep)
                ent = ent.replace(".", "").replace(",", "")
                v, d = float(f"{ent}.{frac}"), len(frac)
            out.append((-v if neg else v, d))
        except ValueError:
            pass

    if "," in t and "." in t:
        add(t, "," if t.rfind(",") > t.rfind(".") else ".")
    elif "," in t or "." in t:
        sep = "," if "," in t else "."
        if re.fullmatch(rf"\d{{1,3}}(\{sep}\d{{3}})+", t):
            add(t, None)                      # thousands: 1.046 / 1,234
        if t.count(sep) == 1:
            add(t, sep)                       # decimal: 1.046 (JSON) / 36,14
    else:
        add(t, None)
    return out


def numeros(texto: str) -> list[tuple[str, list[tuple[float, int]]]]:
    """Numbers of a text: [(as written, their readings)]."""
    limpio = _MESES.sub(" ", _QUITAR.sub(" ", texto or ""))
    return [(m.group(), _lecturas(m.group())) for m in _NUM.finditer(limpio)]


_CON_UNIDAD = re.compile(r"\s*(?:€|%|eur|usd|\$|kwh|k?w\b)", re.I)


def _es_anio(lecturas: list[tuple[float, int]], despues: str) -> bool:
    """"2026" is a year, but "2010 €" or "2030 kWh" is an amount and gets checked."""
    if len(lecturas) != 1:
        return False
    v, d = lecturas[0]
    return d == 0 and 1990 <= v <= 2040 and not _CON_UNIDAD.match(despues)


def _ignorable(tok: str, lecturas: list[tuple[float, int]], despues: str) -> bool:
    """Years, small counts without a unit ("2 invoices", "3 tiers") and zeros."""
    if not lecturas:
        return True
    if _es_anio(lecturas, despues):
        return True
    v, d = lecturas[0]
    if d == 0 and len(lecturas) == 1:
        if abs(v) <= 12 and not _CON_UNIDAD.match(despues):
            return True
    return v == 0


class _Fuente:
    def __init__(self, textos: list[str]):
        vals: set[float] = set()
        bases: dict[str, set[float]] = {}
        for t in textos:
            t = _limpiar_fuente(t)
            for b in _BYTES.findall(t):
                bases.setdefault("b", set()).add(float(b))
            limpio = _MESES.sub(" ", _QUITAR.sub(" ", t))
            for m in _NUM.finditer(limpio):
                u = _UD_DETRAS.match(limpio, m.end())
                for v, _d in _lecturas(m.group()):
                    vals.add(round(v, 6))
                    vals.add(round(abs(v), 6))
                    if u:
                        dim, k = _UDS[u.group(1).lower()]
                        bases.setdefault(dim, set()).add(abs(v) * k)
        self.vals = sorted(vals)
        self.bases = {d: sorted(s) for d, s in bases.items()}

    def hay(self, x: float, tol: float, dim: str | None = None) -> bool:
        vals = self.vals if dim is None else self.bases.get(dim, [])
        i = bisect.bisect_left(vals, x - tol)
        return i < len(vals) and vals[i] <= x + tol

    def en_otra_unidad(self, ud: str, lect: list[tuple[float, int]]) -> bool:
        """"2,45 GHz" with "2450 MHz" in the sources: compared in the base unit, exactly."""
        dim, k = _UDS[ud.lower()]
        return any(self.hay(abs(v) * k, tolerancia(v, d) * k, dim) for v, d in lect)


def _derivable(x: float, tol: float, operandos: list[float], pct: bool = False,
               es_pct: list[bool] | None = None) -> bool:
    """x = a ± b, a·b, a/b, a/b·100 or (b/a − 1)·100, with a and b numbers of the answer ITSELF.

    Only the answer's own numbers are used: with the thousands of numbers in the data, almost any
    invented figure would come out as the sum of two of them. The model shows the operands of what
    it computes ("from 159.50 to 164.30, +3.0 %"); a sum of many rows is not explained here and goes
    to the model review.

    A PERCENTAGE (`pct`) that is not in the sources is only explained by adding or subtracting other
    percentages of the answer. A quotient does NOT explain it: the division may be right while the
    chosen figures are wrong, and Python cannot see that. A computed percentage has to come from a
    `calc` tool (whose result is in the sources) or it goes to the model review, which checks that
    the figures are the right ones."""
    es_pct = es_pct if es_pct is not None and len(es_pct) == len(operandos) else [False] * len(operandos)
    pares = [(o, p) for o, p in zip(operandos, es_pct) if o and abs(o - x) > tol]   # not with itself
    for a, pa in pares:
        for b, pb in pares:
            if pct:
                rs = [a + b, a - b] if pa and pb else []
            else:
                rs = [a + b, a - b, a * b, a / b, a / b * 100, (a / b - 1) * 100]
            for r in rs:
                if abs(abs(r) - x) <= tol:
                    return True
    # The total of a column of a table in the answer: 3 to 15 consecutive numbers with the same
    # stride (each row contributes one). `operandos` keeps the order of appearance.
    # A percentage only adds up a column of percentages.
    if pct:
        operandos = [o for o, p in zip(operandos, es_pct) if p]
    n = len(operandos)
    for salto in range(1, 7):
        for ini in range(n):
            suma, k = 0.0, 0
            for i in range(ini, n, salto):
                if abs(operandos[i] - x) <= tol and k:      # the total itself closes the column
                    break
                suma += operandos[i]; k += 1
                if k > 15 or suma - x > tol:
                    break
                if k >= 3 and abs(suma - x) <= tol:
                    return True
    return False


def tolerancia(v: float, decimales: int) -> float:
    """Half of the last written digit, plus 0.1 % for large rounded figures ("33.286 €")."""
    return max(0.5 * 10 ** -decimales, 0.001 * abs(v)) + 1e-9


def sin_explicar(respuesta: str, fuentes: list[str]) -> list[str]:
    """Numbers of the answer that are neither in the sources nor follow from a simple calculation.
    A doubtful percentage comes back with " %" so the model review knows what it is."""
    f = _Fuente(fuentes)
    limpio = _MESES.sub(" ", _QUITAR.sub(" ", respuesta or ""))
    pendientes, operandos, es_pct = [], [], []
    for m in _NUM.finditer(limpio):
        tok, lect = m.group(), _lecturas(m.group())
        pct = bool(_PCT.match(limpio[m.end():m.end() + 3]))
        despues = limpio[m.end():m.end() + 6]
        if not _es_anio(lect, despues):     # a year is not an operand: 6.078 = 2026 × 3
            operandos += [abs(v) for v, _ in lect]
            es_pct += [pct] * len(lect)
        if _ignorable(tok, lect, despues):
            continue
        if any(f.hay(abs(v), tolerancia(v, d)) for v, d in lect):
            continue
        u = _UD_DETRAS.match(limpio, m.end())
        if u and f.en_otra_unidad(u.group(1), lect):
            continue
        pendientes.append((tok, lect, pct))
    return [tok + (" %" if pct else "") for tok, lect, pct in pendientes
            if not any(_derivable(abs(v), tolerancia(v, d), operandos, pct, es_pct) for v, d in lect)]
