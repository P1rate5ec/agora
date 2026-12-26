"""Rows in every table of the database as it is now, found by reflection, so that migrations meet data everywhere.
Runs in the api container: python - <rows per table>. Values are made up from the column types only."""
import datetime as dt
import os
import sys

import sqlalchemy as sa

rows = int(sys.argv[1])
engine = sa.create_engine(os.environ["AGORA_DATABASE_URL"])
NOW = dt.datetime.now(dt.UTC)
VECTOR = "[" + ",".join(["0.1"] * 256) + "]"


def kind(column: dict) -> str:
    # pgvector's type is unknown to plain SQLAlchemy reflection
    return "vector" if isinstance(column["type"], sa.types.NullType) else column["type"].compile(engine.dialect)


def value(column: dict, i: int) -> object:
    t = kind(column).upper()
    if t == "VECTOR":
        return VECTOR
    if "JSON" in t:
        return "{}"
    if "BOOL" in t:
        return False
    if "TIMESTAMP" in t:
        return NOW
    if t == "DATE":
        return NOW.date()
    if any(k in t for k in ("INT", "NUMERIC", "FLOAT", "DOUBLE", "REAL")):
        return i + 1
    if "BYTEA" in t:
        return b"x" * 64
    text = f"seed{i}@example.test" if column["name"] == "email" else f"seed{i}"
    return text[: getattr(column["type"], "length", None) or 1000]


tables = sa.inspect(engine)
empty: dict[str, str] = {}
names = [t for t in tables.get_table_names() if t not in ("alembic_version", "core_job_runs")]
with engine.connect() as db:
    db.execute(sa.text("set session_replication_role = replica"))  # no foreign key checks
    for table in names:
        keys = set(tables.get_pk_constraint(table)["constrained_columns"])
        columns = [c for c in tables.get_columns(table) if c["name"] in keys or not c.get("default")]
        into = ", ".join(f'"{c["name"]}"' for c in columns)
        values = ", ".join(f"cast(:p{n} as {kind(c)})" for n, c in enumerate(columns))
        done = 0
        for i in range(rows):
            try:
                with db.begin_nested():
                    db.execute(sa.text(f'insert into "{table}" ({into}) values ({values})'), {f"p{n}": value(c, i) for n, c in enumerate(columns)})
                done += 1
            except sa.exc.DBAPIError as e:
                why = str(e).splitlines()[0][:150]
        if not done:
            empty[table] = why
    db.commit()
print(f"rows in {len(names) - len(empty)} of {len(names)} tables")
for table, why in empty.items():
    print(f"  none in {table}: {why}")
