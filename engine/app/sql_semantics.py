"""What a SELECT means: the unit, kind and source of every output column.

Compiler-generated queries carry their own metadata. This module is for SQL written by the
model on the exploratory route. It is table-driven from the published model and rejects what
it cannot interpret: unknown columns, different units added together, a month-end balance
summed across months, entity-currency amounts added across currencies.
"""

from dataclasses import dataclass, field, replace

import sqlglot
from sqlglot import exp

from app.errors import ServiceError


def fail(message):
    raise ServiceError("semantic_sql", message)


@dataclass(frozen=True)
class Meaning:
    label: str = ""
    unit: str | None = None
    numeric: bool = False
    role: str = "scalar"          # measure | dimension | date | key | scalar
    kind: str | None = None       # flow | balance | series
    aggregate: bool = False
    sources: frozenset = field(default_factory=frozenset)
    views: frozenset = field(default_factory=frozenset)
    column: str | None = None     # the source column, while the value is that column unchanged
    summarised: bool = False      # read from a CTE or subquery that aggregated it

    def public(self, grouped):
        fmt = ("money" if self.unit == "AED" else "percent" if self.unit == "%"
               else "date" if self.role == "date"
               else "number" if self.numeric else "text")
        return {
            "label": self.label, "unit": self.unit, "numeric": self.numeric,
            "quantity": self.numeric and self.role == "measure", "format": fmt,
            "grain": "aggregate" if (self.aggregate or self.summarised or grouped) else "row",
            "semantic_role": self.role, "kind": self.kind, "aggregate": self.aggregate,
            "views": sorted(self.views), "source_columns": sorted(self.sources),
            "metric_id": None, "review_status": "exploratory",
        }


SCALAR = Meaning()
PASS_THROUGH = (exp.Round, exp.Abs, exp.Ceil, exp.Floor, exp.Paren, exp.Neg, exp.Nullif)
TEXT_FUNCTIONS = (exp.Upper, exp.Lower, exp.Trim, exp.Concat, exp.Substring, exp.Initcap)
BOOLEAN = (exp.Predicate, exp.Connector, exp.Not, exp.Boolean)
AGGREGATES = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)


def pretty(name):
    text = name.replace("_", " ").strip()
    if text.lower().endswith(" aed"):
        text = text[:-4]
    if text.lower().endswith(" pct"):
        text = text[:-4] + " %"
    return text[:1].upper() + text[1:]


def combine(*meanings):
    sources = frozenset().union(*(m.sources for m in meanings))
    views = frozenset().union(*(m.views for m in meanings))
    return sources, views


def is_hundred(node):
    return isinstance(node, exp.Literal) and not node.is_string and float(node.this) == 100.0


def hundredfold(node):
    """True when an expression is multiplied by 100 at its top, as in 100 * SUM(a)."""
    while isinstance(node, (exp.Paren, exp.Round)):
        node = node.this
    return isinstance(node, exp.Mul) and any(
        is_hundred(n) or hundredfold(n) for n in (node.left, node.right))


def unit_of(meaning):
    """The unit for arithmetic checks: a numeric measure with no unit is a count."""
    if meaning.unit:
        return meaning.unit
    return "count" if meaning.role == "measure" and meaning.numeric else None


def output_name(node):
    """The name PostgreSQL gives an output column, or '' where it would make one up."""
    if isinstance(node, exp.Alias):
        return node.alias.lower()
    while isinstance(node, (exp.Cast, exp.TryCast)):
        node = node.this
    return node.name.lower() if isinstance(node, exp.Column) else ""


def derived(env):
    """Columns read from a CTE or subquery are rows of that result, not aggregates here."""
    return {k: replace(v, aggregate=False, summarised=v.aggregate or v.summarised)
            for k, v in env.items()}


class Inspector:
    def __init__(self, model):
        self.model = model

    def view_env(self, name):
        if name not in self.model.views:
            fail(f"analytics.{name} is not an approved view.")
        env = {}
        for column, info in self.model.columns(name).items():
            role = info["role"]
            env[column] = Meaning(
                label=info["label"], unit=info["unit"], numeric=info["numeric"],
                role="measure" if role in ("flow", "balance", "series", "local", "days", "count")
                else "date" if role == "date" else "key" if role == "key" else "dimension",
                kind=role if role in ("flow", "balance", "series") else None,
                sources=frozenset({f"{name}.{column}"}), views=frozenset({name}),
                column=column)
        return env

    def source_env(self, node, ctes):
        """The columns a SELECT reads: its view, a CTE, or a subquery in FROM."""
        source = node.args.get("from_") or node.args.get("from")
        if source is None:
            fail("A query must read from an approved view.")
        table = source.this
        if isinstance(table, exp.Table):
            name = table.name.lower()
            return derived(ctes[name]) if (not table.db and name in ctes) else self.view_env(name)
        if isinstance(table, exp.Subquery):
            return derived(self.select(table, ctes))
        fail("Unsupported FROM clause.")

    @staticmethod
    def keys(items, env, projections=()):
        """Columns a GROUP BY or PARTITION BY keeps apart: bare columns only, by name, by
        position or by output alias, with the view column each one is a copy of."""
        aliases = {output_name(p): p for p in projections if output_name(p)}
        names = set()
        for item in items:
            if isinstance(item, exp.Literal) and not item.is_string and item.this.isdigit() \
                    and 0 < int(item.this) <= len(projections):
                item = projections[int(item.this) - 1]
            elif isinstance(item, exp.Column) and item.name.lower() not in env \
                    and item.name.lower() in aliases:
                names.add(item.name.lower())
                item = aliases[item.name.lower()]
            while isinstance(item, (exp.Alias, exp.Paren)):
                item = item.this
            if isinstance(item, exp.Column):
                name = item.name.lower()
                names.add(name)
                if name in env and env[name].column:
                    names.add(env[name].column)
        return names

    def check_nested(self, node, env, ctes):
        """Columns in WHERE and HAVING subqueries must exist in their view or the outer one."""
        for clause in (node.args.get("where"), node.args.get("having")):
            for sub in (clause.find_all(exp.Select) if clause is not None else []):
                if sub.find_ancestor(exp.Select) is not node:
                    continue
                inner = {**env, **self.source_env(sub, ctes)}
                outputs = {output_name(p) for p in sub.expressions} - {""}
                for column in sub.find_all(exp.Column):
                    if column.find_ancestor(exp.Select) is sub and column.name.lower() not in \
                            inner and column.name.lower() not in outputs:
                        fail(f"Column {column.name} does not exist in the queried view.")
                self.check_nested(sub, inner, ctes)

    def select(self, node, ctes):
        if isinstance(node, exp.Subquery):
            node = node.this
        if isinstance(node, exp.SetOperation):
            left = self.select(node.left, ctes)
            left_grouped = self.last_grouped
            right = self.select(node.right, ctes)
            if list(left) != list(right):
                fail("Both sides of a UNION must return the same named columns.")
            for name in left:
                if unit_of(left[name]) != unit_of(right[name]):
                    fail(f"Both sides of a UNION must give {name} in the same unit.")
            self.last_grouped = left_grouped or self.last_grouped
            return left
        if not isinstance(node, exp.Select):
            fail("Only SELECT statements can be interpreted.")
        ctes = dict(ctes)
        for cte in (node.args.get("with_") or node.args.get("with")
                    or exp.With(expressions=[])).expressions:
            ctes[cte.alias.lower()] = self.select(cte.this, ctes)
        env = self.source_env(node, ctes)
        group = node.args.get("group")
        grouped_columns = self.keys(group.expressions if group else [], env, node.expressions)
        outputs = {output_name(p) for p in node.expressions} - {""}
        # Every column used anywhere in this SELECT must exist in its source.
        own = [c for c in node.find_all(exp.Column) if c.find_ancestor(exp.Select) is node]
        for column in own:
            if column.name.lower() not in env and column.name.lower() not in outputs:
                fail(f"Column {column.name} does not exist in the queried view.")
        self.check_nested(node, env, ctes)
        result = {}
        grouped = group is not None
        for projection in node.expressions:
            if isinstance(projection, exp.Star) or (
                    isinstance(projection, exp.Column) and isinstance(projection.this, exp.Star)):
                fail("SELECT * is not allowed; name the columns needed.")
            name = output_name(projection)
            if not name:
                fail("Every output column needs a name.")
            if name in result:
                fail(f"Output column {name} is repeated.")
            inner = projection.this if isinstance(projection, exp.Alias) else projection
            meaning = self.infer(inner, env, grouped_columns)
            label = pretty(name)
            if meaning.label and (
                    (isinstance(inner, exp.Column) and name == inner.name.lower())
                    or (name in env and meaning.label == env[name].label
                        and {s.split(".")[-1] for s in meaning.sources} == {name})):
                label = meaning.label
            grouped = grouped or meaning.aggregate or meaning.summarised
            result[name] = replace(meaning, label=label)
        self.last_grouped = grouped
        return result

    def infer(self, node, env, grouped):
        meaning = self.meaning(node, env, grouped)
        if meaning.column and not isinstance(node, (exp.Column, exp.Paren)):
            meaning = replace(meaning, column=None)
        return meaning

    def aggregate(self, node, env, grouped, over=None):
        """COUNT, SUM, AVG, MIN or MAX; `over` is the PARTITION BY keys of a window."""
        if isinstance(node, exp.Count):
            arg = node.this
            inner = SCALAR if isinstance(arg, exp.Star) or arg is None else self.infer(
                arg.expressions[0] if isinstance(arg, exp.Distinct) else arg, env, grouped)
            return Meaning(label="Count", unit=None, numeric=True, role="measure",
                           aggregate=True, sources=inner.sources, views=inner.views)
        inner = self.infer(node.this, env, grouped)
        if inner.aggregate and over is None:
            fail("An aggregate cannot be aggregated again in the same SELECT.")
        keys = grouped if over is None else over
        if isinstance(node, (exp.Sum, exp.Avg)):
            if not inner.numeric:
                fail("Only numeric columns can be summed or averaged.")
            if inner.kind == "series" and "month" not in keys:
                fail("A month-end balance cannot be added across months. Group by month, "
                     "or use v_bank_position for the balance as of the load date.")
            if inner.unit == "entity currency" and "currency" not in keys:
                fail("Amounts in entity currency cannot be added across currencies. "
                     "Group by currency or use the AED column.")
        return replace(inner, aggregate=True, role="measure" if inner.numeric else inner.role)

    def meaning(self, node, env, grouped):
        if isinstance(node, exp.Column):
            name = node.name.lower()
            if name not in env:
                fail(f"Column {node.name} does not exist in the queried view.")
            return env[name]
        if isinstance(node, (exp.Literal, exp.Placeholder, exp.Parameter, exp.Null,
                             exp.CurrentDate, exp.CurrentTimestamp, exp.Interval)):
            numeric = isinstance(node, exp.Literal) and not node.is_string
            return replace(SCALAR, numeric=numeric)
        if isinstance(node, BOOLEAN):
            for column in node.find_all(exp.Column):
                self.infer(column, env, grouped)
            return SCALAR
        if isinstance(node, (exp.Cast, exp.TryCast)):
            inner = self.infer(node.this, env, grouped)
            textual = node.to.is_type(*exp.DataType.TEXT_TYPES)
            return replace(inner, numeric=inner.numeric and not textual)
        if isinstance(node, AGGREGATES):
            return self.aggregate(node, env, grouped)
        if isinstance(node, exp.Window):
            function = node.this
            if isinstance(function, (exp.RowNumber, exp.Rank, exp.DenseRank)) or (
                    isinstance(function, exp.Anonymous)
                    and function.name.upper() in ("ROW_NUMBER", "RANK", "DENSE_RANK")):
                return Meaning(label="Rank", numeric=True, role="measure", aggregate=True)
            if isinstance(function, AGGREGATES):
                return self.aggregate(function, env, grouped, over=self.keys(
                    node.args.get("partition_by") or [], env))
            return self.infer(function, env, grouped)
        if isinstance(node, (exp.Add, exp.Sub)):
            left, right = (self.infer(node.left, env, grouped),
                           self.infer(node.right, env, grouped))
            sources, views = combine(left, right)
            if left.role == "date" and right.role == "date":
                if isinstance(node, exp.Add):
                    fail("Two dates cannot be added.")
                return Meaning(label="Days", unit="days", numeric=True, role="measure",
                               aggregate=left.aggregate or right.aggregate,
                               sources=sources, views=views)
            if left.role == "date" or right.role == "date":
                date_side = left if left.role == "date" else right
                return replace(date_side, sources=sources, views=views)
            if unit_of(left) and unit_of(right) and unit_of(left) != unit_of(right):
                fail(f"Cannot add or subtract {unit_of(left)} and {unit_of(right)}.")
            if (left.role == "measure" or right.role == "measure") and not (
                    left.numeric and right.numeric):
                fail("Arithmetic needs numeric values on both sides.")
            base = left if left.role == "measure" else right
            return replace(base, unit=left.unit or right.unit, numeric=True,
                           aggregate=left.aggregate or right.aggregate,
                           sources=sources, views=views)
        if isinstance(node, exp.Mul):
            left, right = (self.infer(node.left, env, grouped),
                           self.infer(node.right, env, grouped))
            sources, views = combine(left, right)
            if left.role == "measure" and right.role == "measure" and left.unit and right.unit \
                    and "ratio" not in (left.unit, right.unit):
                fail("Two amounts cannot be multiplied together.")
            base = left if left.unit else right if right.unit else (
                left if left.role == "measure" else right)
            unit = base.unit
            if (is_hundred(node.left) or is_hundred(node.right)) and unit == "ratio":
                unit = "%"
            return replace(base, unit=unit, numeric=True,
                           aggregate=left.aggregate or right.aggregate,
                           sources=sources, views=views)
        if isinstance(node, exp.Div):
            left, right = (self.infer(node.left, env, grouped),
                           self.infer(node.right, env, grouped))
            sources, views = combine(left, right)
            above, below = unit_of(left), unit_of(right)
            if above and above == below:
                unit = "%" if hundredfold(node.left) else "ratio"
            elif below in (None, "count"):
                unit = left.unit
            else:
                unit = "ratio"
            return Meaning(label="Ratio", unit=unit, numeric=True, role="measure",
                           kind=left.kind, aggregate=left.aggregate or right.aggregate,
                           sources=sources, views=views)
        if isinstance(node, PASS_THROUGH):
            return self.infer(node.this, env, grouped)
        if isinstance(node, (exp.Coalesce, exp.Greatest, exp.Least)):
            parts = [self.infer(a, env, grouped) for a in [node.this, *node.expressions]]
            typed = [p for p in parts if p.role != "scalar"] or parts
            units = {unit_of(p) for p in typed} - {None}
            if len(units) > 1:
                fail("Values with different units cannot be combined.")
            sources, views = combine(*parts)
            return replace(typed[0], sources=sources, views=views,
                           aggregate=any(p.aggregate for p in parts))
        if isinstance(node, (exp.Case, exp.If)):
            branches = ([i.args["true"] for i in node.args.get("ifs", [])]
                        + ([node.args["default"]] if node.args.get("default") is not None else [])
                        ) if isinstance(node, exp.Case) else [
                node.args["true"], *([node.args["false"]] if node.args.get("false") is not None else [])]
            conditions = ([i.this for i in node.args.get("ifs", [])]
                          if isinstance(node, exp.Case) else [node.this])
            parts = [self.infer(b, env, grouped) for b in branches]
            for condition in conditions:
                self.infer(condition, env, grouped)
            typed = [p for p in parts if p.role != "scalar"]
            sources, views = combine(*parts, *[
                self.infer(c, env, grouped) for cond in conditions
                for c in cond.find_all(exp.Column)])
            if not typed:
                numeric = all(p.numeric for p in parts)
                return Meaning(label="Group", numeric=numeric,
                               role="measure" if numeric else "dimension",
                               sources=sources, views=views)
            units = {unit_of(p) for p in typed} - {None}
            if len(units) > 1:
                fail("The branches of a CASE must share one unit.")
            return replace(typed[0], sources=sources, views=views,
                           aggregate=any(p.aggregate for p in parts))
        if isinstance(node, TEXT_FUNCTIONS):
            parts = [self.infer(c, env, grouped) for c in node.find_all(exp.Column)]
            sources, views = combine(*parts) if parts else (frozenset(), frozenset())
            return Meaning(label=parts[0].label if parts else "Text", role="dimension",
                           sources=sources, views=views)
        if isinstance(node, exp.Length):
            inner = self.infer(node.this, env, grouped)
            return replace(inner, numeric=True, unit=None, role="measure")
        if isinstance(node, (exp.DateTrunc, exp.TimestampTrunc)):
            inner = self.infer(node.this, env, grouped)
            return replace(inner, role="date", numeric=False, unit=None)
        if isinstance(node, exp.Extract):
            inner = self.infer(node.expression, env, grouped)
            return replace(inner, role="dimension", numeric=True, unit=None)
        if isinstance(node, exp.Subquery):
            fail("Scalar subqueries are not supported; use a CTE.")
        fail(f"{type(node).__name__.upper()} has no verified analytical interpretation.")


def inspect_sql(sql, parameters=None, filters=None, model=None):
    """Return {output_column: metadata} or raise a semantic_sql ServiceError."""
    if model is None:
        from app.domain import current_model

        model = current_model()
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.ParseError as error:
        raise ServiceError("unsafe_sql", "SQL must be valid PostgreSQL SELECT syntax.") from error
    inspector = Inspector(model)
    outputs = inspector.select(tree, {})
    return {name: meaning.public(inspector.last_grouped) for name, meaning in outputs.items()}
