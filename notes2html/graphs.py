"""Graphs drawn by code: exact curves and points from a formula, as inline SVG.

The writer describes a graph (axis labels, ranges, formulas such as "3*x" or
"k/x" with numbers filled in, labelled points); code evaluates the formulas
safely (only arithmetic, x, pi, e and a few functions - no Python is run) and
draws axes, ticks, grid, curves and points. Every value on the picture is
computed, so a graph of y = 7t really passes through (2, 14).
"""

from __future__ import annotations

import ast
import html
import itertools
import math
import re

import numpy as np

W, H = 560, 360
LEFT, RIGHT, TOP, BOTTOM = 52, 20, 20, 44
SAMPLES = 400
COLOURS = ["var(--c1)", "var(--c2)", "var(--c3)", "var(--c4)"]
_FUNCS = {"sqrt": np.sqrt, "sin": np.sin, "cos": np.cos, "tan": np.tan, "log": np.log,
          "ln": np.log, "log10": np.log10, "exp": np.exp, "abs": np.abs, "cbrt": np.cbrt}
_CONSTS = {"pi": math.pi, "e": math.e}
_IDS = itertools.count(1)      # a clip-path id per graph on the page
_OPS = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply,
        ast.Div: np.divide, ast.Pow: np.power}


class GraphError(ValueError):
    """A formula or graph description that cannot be drawn."""


def _normalise(expr: str) -> str:
    """A formula as people write it ("y = 2x^2", "3(x+1)") in Python syntax ("2*x**2")."""
    s = (expr or "").strip().lower()
    s = re.sub(r"^\s*[a-z]\s*=", "", s)                   # "y = 3x" -> "3x"
    s = (s.replace("^", "**").replace("×", "*").replace("·", "*").replace("−", "-")
         .replace("÷", "/").replace("√", "sqrt").replace("π", "pi"))
    # 2x -> 2*x, 3(x) -> 3*(x); not the 10 in "log10(" (a number glued to a name)
    s = re.sub(r"(?<![a-z_\d.])(\d+(?:\.\d+)?)\s*(?=[a-z(])", r"\1*", s)
    s = re.sub(r"\)\s*(?=[\w(])", ")*", s)                 # (x)(x) -> (x)*(x)
    s = re.sub(r"\bx\s*(?=\()", "x*", s)                   # x(x+1) -> x*(x+1)
    return s.strip()


def compile_expr(expr: str):
    """A function of x (numpy array) for a formula, or GraphError.

    Only numbers, x, pi, e, + - * / **, and sqrt/sin/cos/tan/log/ln/exp/abs/cbrt.
    """
    try:
        tree = ast.parse(_normalise(expr), mode="eval")
    except SyntaxError as e:
        raise GraphError(f"cannot read formula {expr!r}") from e

    def check(node):
        """True when every part of the formula is allowed; GraphError otherwise."""
        if isinstance(node, ast.Expression):
            return check(node.body)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return check(node.left) and check(node.right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return check(node.operand)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return True
        if isinstance(node, ast.Name) and (node.id == "x" or node.id in _CONSTS):
            return True
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in _FUNCS and len(node.args) == 1 and not node.keywords):
            return check(node.args[0])
        raise GraphError(f"formula {expr!r} uses something not allowed")

    check(tree)

    def run(node, x):
        """The value of the checked formula at x (a numpy array)."""
        if isinstance(node, ast.Expression):
            return run(node.body, x)
        if isinstance(node, ast.BinOp):
            return _OPS[type(node.op)](run(node.left, x), run(node.right, x))
        if isinstance(node, ast.UnaryOp):
            v = run(node.operand, x)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.Constant):
            return np.full_like(x, float(node.value))
        if isinstance(node, ast.Name):
            return x if node.id == "x" else np.full_like(x, _CONSTS[node.id])
        return _FUNCS[node.func.id](run(node.args[0], x))

    def f(x):
        """The formula at x; impossible values (1/0, sqrt of a negative) become NaN."""
        with np.errstate(all="ignore"):
            y = np.asarray(run(tree, np.asarray(x, dtype=float)), dtype=float)
        y[~np.isfinite(y)] = np.nan
        return y
    return f


def _nice_step(span: float, target: int = 8) -> float:
    """A round axis step (1, 2, 2.5 or 5 times a power of ten) giving about `target` ticks over `span`."""
    raw = span / max(target, 1)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _fmt(v: float) -> str:
    """An axis number: whole numbers without decimals."""
    return f"{v:.0f}" if abs(v - round(v)) < 1e-9 else f"{v:g}"


def _plain(text: str) -> str:
    """Label text without LaTeX delimiters, escaped for SVG."""
    t = re.sub(r"\\[()\[\]]", "", text or "")
    t = t.replace("\\propto", "∝").replace("\\times", "×").replace("^2", "²").replace("^3", "³")
    t = re.sub(r"\\([a-zA-Z]+)", r"\1", t).replace("{", "").replace("}", "")
    return html.escape(t.strip())


def render_graph(spec: dict) -> str:
    """Inline SVG for a graph description.

    Args:
        spec (dict): x_label, y_label, x_min, x_max, y_min, y_max (y_min == y_max: auto),
            curves [{expr, label}], points [{x, y, label}].

    Raises:
        GraphError: No curve or point can be drawn.
    """
    x0, x1 = float(spec.get("x_min", 0)), float(spec.get("x_max", 0))
    if not x1 > x0:
        x0, x1 = -5.0, 5.0
    xs = np.linspace(x0, x1, SAMPLES)
    curves = []
    for c in spec.get("curves") or []:
        ys = compile_expr(c["expr"])(xs)
        if np.isfinite(ys).any():
            curves.append((c, ys))
    points = [p for p in spec.get("points") or []
              if all(isinstance(p.get(k), (int, float)) and math.isfinite(p[k]) for k in ("x", "y"))]
    if not curves and not points:
        raise GraphError("nothing to draw")

    y0, y1 = float(spec.get("y_min", 0)), float(spec.get("y_max", 0))
    if not y1 > y0:
        vals = np.concatenate([ys[np.isfinite(ys)] for _, ys in curves] +
                              [np.array([p["y"] for p in points], dtype=float)])
        lo, hi = float(np.percentile(vals, 1)), float(np.percentile(vals, 99))
        lo, hi = min(lo, 0.0), max(hi, 0.0)
        if hi - lo < 1e-9:
            hi = lo + 1
        pad = (hi - lo) * 0.08
        y0, y1 = lo - (pad if lo < 0 else 0), hi + pad

    pw, ph = W - LEFT - RIGHT, H - TOP - BOTTOM

    def sx(v):
        """An x value as an SVG x coordinate."""
        return LEFT + (v - x0) / (x1 - x0) * pw

    def sy(v):
        """A y value as an SVG y coordinate (SVG y grows downwards)."""
        return TOP + (y1 - v) / (y1 - y0) * ph

    out = [f'<svg class="graph-svg" viewBox="0 0 {W} {H}" role="img" '
           f'aria-label="{_plain(spec.get("title") or spec.get("y_label") or "graph")}">']
    xstep, ystep = _nice_step(x1 - x0), _nice_step(y1 - y0)
    ax_x = sx(min(max(0.0, x0), x1))        # y axis sits at x = 0 when 0 is in range
    ax_y = sy(min(max(0.0, y0), y1))
    v = math.ceil(x0 / xstep) * xstep
    while v <= x1 + 1e-9:
        X = sx(v)
        out.append(f'<line class="g-grid" x1="{X:.1f}" y1="{TOP}" x2="{X:.1f}" y2="{TOP + ph}"/>')
        if abs(v) > 1e-9 or not (y0 <= 0 <= y1 and x0 <= 0 <= x1):
            out.append(f'<text class="g-tick" x="{X:.1f}" y="{ax_y + 14:.1f}" '
                       f'text-anchor="middle">{_fmt(v)}</text>')
        v += xstep
    v = math.ceil(y0 / ystep) * ystep
    while v <= y1 + 1e-9:
        Y = sy(v)
        out.append(f'<line class="g-grid" x1="{LEFT}" y1="{Y:.1f}" x2="{LEFT + pw}" y2="{Y:.1f}"/>')
        if abs(v) > 1e-9:
            out.append(f'<text class="g-tick" x="{ax_x - 6:.1f}" y="{Y + 4:.1f}" '
                       f'text-anchor="end">{_fmt(v)}</text>')
        v += ystep
    out.append(f'<line class="g-axis" x1="{LEFT}" y1="{ax_y:.1f}" x2="{LEFT + pw}" y2="{ax_y:.1f}"/>')
    out.append(f'<line class="g-axis" x1="{ax_x:.1f}" y1="{TOP}" x2="{ax_x:.1f}" y2="{TOP + ph}"/>')
    if x0 <= 0 <= x1 and y0 <= 0 <= y1:
        out.append(f'<text class="g-tick" x="{ax_x - 6:.1f}" y="{ax_y + 14:.1f}" text-anchor="end">O</text>')
    out.append(f'<text class="g-label" x="{LEFT + pw:.1f}" y="{ax_y - 6:.1f}" '
               f'text-anchor="end">{_plain(spec.get("x_label", "x"))}</text>')
    out.append(f'<text class="g-label" x="{ax_x + 6:.1f}" y="{TOP + 12}">'
               f'{_plain(spec.get("y_label", "y"))}</text>')

    clip = f"plot{next(_IDS)}"
    out.append(f'<clipPath id="{clip}"><rect x="{LEFT}" y="{TOP}" width="{pw}" height="{ph}"/></clipPath>')
    for i, (c, ys) in enumerate(curves):
        colour = COLOURS[i % len(COLOURS)]
        segs, cur = [], []
        jump = (y1 - y0) * 3
        for xv, yv in zip(xs, ys, strict=True):
            if not np.isfinite(yv) or (cur and abs(yv - cur[-1][1]) > jump):
                if len(cur) > 1:
                    segs.append(cur)
                cur = [] if not np.isfinite(yv) else [(xv, yv)]
                continue
            cur.append((xv, yv))
        if len(cur) > 1:
            segs.append(cur)
        for seg in segs:
            d = "M" + " L".join(f"{sx(a):.1f},{sy(b):.1f}" for a, b in seg)
            out.append(f'<path class="g-curve" clip-path="url(#{clip})" d="{d}" style="stroke:{colour}"/>')
        if c.get("label"):
            vis = [(a, b) for a, b in zip(xs, ys, strict=True) if np.isfinite(b) and y0 <= b <= y1]
            if vis:
                a, b = vis[int(len(vis) * 0.85)]
                out.append(f'<text class="g-curve-label" x="{sx(a) - 8:.1f}" y="{sy(b) - 10:.1f}" '
                           f'text-anchor="end" style="fill:{colour}">{_plain(c["label"])}</text>')
    for p in points:
        if not (x0 <= p["x"] <= x1 and y0 <= p["y"] <= y1):
            continue
        X, Y = sx(p["x"]), sy(p["y"])
        out.append(f'<circle class="g-point" cx="{X:.1f}" cy="{Y:.1f}" r="4"/>')
        if p.get("label"):
            right = LEFT + pw * 0.8 < X           # near the right edge: label on the left
            out.append(f'<text class="g-point-label" x="{X - 7 if right else X + 7:.1f}" '
                       f'y="{Y - 7:.1f}" text-anchor="{"end" if right else "start"}">'
                       f'{_plain(p["label"])}</text>')
    out.append("</svg>")
    return "".join(out)
