"""Lens detectors and figure arithmetic: pure functions over numbers, no database.

A detector says whether a signal matches; the lens engine (app/lenses.py) decides whether a
match is material and what becomes a finding. Expressions are parsed with `ast` against a
whitelist of numbers, names, + - * /, unary minus and the functions max and min; nothing is
ever passed to eval.
"""

import ast
import operator

COMPARISONS = {"lt": operator.lt, "le": operator.le, "gt": operator.gt, "ge": operator.ge}
BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
FUNCTIONS = {"max": max, "min": min}
SEVERITIES = ("info", "watch", "high")
CHANGE_RULES = ("falls_by", "rises_by", "falls_by_pct", "rises_by_pct")
MIX_RULES = ("rises_by_pp", "falls_by_pp")
# Moves are compared with this slack, so a fall of exactly the rule's size counts despite
# binary floating point (1.0 - 0.8 is 0.19999...).
EPSILON = 1e-9


class ExpressionError(ValueError):
    pass


def parse(expression):
    """The parsed expression, or ExpressionError naming what is not allowed."""
    try:
        tree = ast.parse(str(expression), mode="eval")
    except SyntaxError as error:
        raise ExpressionError(f"cannot parse {expression!r}") from error
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS \
                    or node.keywords or len(node.args) != 2:
                raise ExpressionError(f"only max(a, b) and min(a, b) may be called in "
                                      f"{expression!r}")
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ExpressionError(f"only numbers may appear as constants in {expression!r}")
        elif isinstance(node, ast.BinOp):
            if type(node.op) not in BINARY and not isinstance(node.op, ast.Div):
                raise ExpressionError(f"only + - * / are allowed in {expression!r}")
        elif isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.USub, ast.UAdd)):
                raise ExpressionError(f"only a leading minus is allowed in {expression!r}")
        elif not isinstance(node, (ast.Expression, ast.Name, ast.Load) + tuple(BINARY) +
                            (ast.Div, ast.USub, ast.UAdd)):
            raise ExpressionError(f"{type(node).__name__} is not allowed in {expression!r}")
    return tree


def names_in(expression):
    """Every name an expression reads, function names excluded."""
    tree = parse(expression)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in called}


def evaluate(expression, values):
    """The value of an expression, or None when an input is missing or a division has a
    zero or negative denominator (a ratio over a negative need means nothing)."""

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ExpressionError(f"unknown name {node.id}")
            value = values[node.id]
            return None if value is None else float(value)
        if isinstance(node, ast.UnaryOp):
            inner = walk(node.operand)
            return None if inner is None else (-inner if isinstance(node.op, ast.USub)
                                               else inner)
        if isinstance(node, ast.Call):
            args = [walk(a) for a in node.args]
            return None if None in args else FUNCTIONS[node.func.id](*args)
        left, right = walk(node.left), walk(node.right)
        if left is None or right is None:
            return None
        if isinstance(node.op, ast.Div):
            return None if right <= 0 else left / right
        return BINARY[type(node.op)](left, right)

    return walk(parse(expression))


def band_condition(band):
    """The (operator, limit) of a threshold band."""
    keys = [k for k in COMPARISONS if k in band]
    if len(keys) != 1:
        raise ValueError("a band needs exactly one of lt, le, gt, ge")
    return keys[0], float(band[keys[0]])


def threshold(value, bands):
    """The first band the value falls in, or None."""
    if value is None:
        return None
    for band in bands:
        op, limit = band_condition(band)
        if COMPARISONS[op](float(value), limit):
            return band
    return None


def change(value, previous, rule):
    """Whether the move from previous to value matches a rule such as {falls_by: 0.2}."""
    if value is None or previous is None:
        return False
    (kind, size), = rule.items()
    value, previous, size = float(value), float(previous), float(size)
    if kind == "falls_by":
        return previous - value >= size - EPSILON
    if kind == "rises_by":
        return value - previous >= size - EPSILON
    if previous == 0:
        return False
    moved = (value - previous) / abs(previous) * 100
    return (-moved if kind == "falls_by_pct" else moved) >= size - EPSILON


def share(part, whole):
    """Part as a percentage of whole, or None without a positive whole."""
    if part is None or whole is None or float(whole) <= 0:
        return None
    return float(part) / float(whole) * 100


def mix(part, whole, part_before, whole_before, rule):
    """(fired, share now, share before) for a share that moves by percentage points."""
    now, before = share(part, whole), share(part_before, whole_before)
    if now is None or before is None:
        return False, now, before
    (kind, size), = rule.items()
    moved = now - before
    fired = (moved if kind == "rises_by_pp" else -moved) >= float(size) - EPSILON
    return fired, now, before


def restated(now, before, tolerance_pct):
    """Whether a closed month's figure moved by more than the tolerance (and 1 AED)."""
    now, before = float(now or 0), float(before or 0)
    return abs(now - before) > max(float(tolerance_pct) / 100 * abs(before), 1.0)
