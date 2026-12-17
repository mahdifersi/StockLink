"""Database-level protection of append-only history tables and the order number sequence."""

from django.db import migrations

IMMUTABLE_TABLES = [
    "audit_auditlog",
    "inventory_stockmovement",
    "orders_orderevent",
    "orders_paymentevent",
    "orders_returnreceipt",
]

FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION stocklink_forbid_mutation() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def forward_sql():
    statements = [FUNCTION_SQL, "CREATE SEQUENCE IF NOT EXISTS order_number_seq START 1001;"]
    for table in IMMUTABLE_TABLES:
        statements.append(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION stocklink_forbid_mutation();"
        )
    return statements


def reverse_sql():
    statements = [f"DROP TRIGGER IF EXISTS {t}_immutable ON {t};" for t in IMMUTABLE_TABLES]
    statements += ["DROP FUNCTION IF EXISTS stocklink_forbid_mutation();", "DROP SEQUENCE IF EXISTS order_number_seq;"]
    return statements


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
        ("inventory", "0001_initial"),
        ("orders", "0001_initial"),
    ]
    operations = [migrations.RunSQL(forward_sql(), reverse_sql())]
