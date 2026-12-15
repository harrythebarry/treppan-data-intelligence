"""Expose agreed BDDate values without treating them as confirmed deadlines."""

from collections import defaultdict
from datetime import date, datetime

from alembic import op
from sqlalchemy import text

revision = "007"
down_revision = "006"


def upgrade():
    op.execute(
        "ALTER TABLE analytics.order_snapshot ADD COLUMN buyer_delivery_date date, ADD COLUMN delivery_date_state text NOT NULL DEFAULT 'missing'"
    )
    conn = op.get_bind()
    groups = defaultdict(list)
    for row in conn.execute(text("SELECT batch_id,payload FROM raw.order_details")).mappings():
        code = (row["payload"].get("OCNum") or "").strip()
        if code:
            groups[(row["batch_id"], code)].append(row["payload"].get("BDDate"))
    for (batch, code), values in groups.items():
        dates, invalid = set(), False
        for value in values:
            if not value or not value.strip():
                continue
            try:
                try:
                    parsed = date.fromisoformat(value.strip())
                except ValueError:
                    parsed = datetime.strptime(value.strip(), "%d-%b-%Y").date()
                dates.add(parsed)
            except ValueError:
                invalid = True
        state = (
            "invalid"
            if invalid
            else "conflicting"
            if len(dates) > 1
            else "available"
            if dates
            else "missing"
        )
        value = next(iter(dates)) if state == "available" else None
        conn.execute(
            text(
                "UPDATE analytics.order_snapshot SET buyer_delivery_date=:d,delivery_date_state=:s WHERE batch_id=:b AND order_code=:c"
            ),
            dict(d=value, s=state, b=batch, c=code),
        )
    definition = conn.execute(
        text("SELECT pg_get_viewdef('analytics._orders_scoped'::regclass, true)")
    ).scalar_one()
    marker = "FROM analytics.order_snapshot o"
    if marker not in definition:
        raise RuntimeError("Unexpected scoped-view definition; review delivery migration.")
    definition = definition.replace(
        marker, ", o.buyer_delivery_date, o.delivery_date_state " + marker, 1
    )
    op.execute("CREATE OR REPLACE VIEW analytics._orders_scoped AS " + definition)
    op.execute("""CREATE OR REPLACE VIEW analytics.v_orders AS
    SELECT id,order_code,parent_order,buyer,country,product,style,issue_date,
    order_status,delivery_status,ordered_pieces,shipped_pieces,unit,reconciliation,
    buyer_delivery_date,delivery_date_state
    FROM analytics._orders_scoped WHERE has_summary""")


def downgrade():
    raise RuntimeError(
        "Delivery enrichment rollback requires an explicit dependent-view migration."
    )
