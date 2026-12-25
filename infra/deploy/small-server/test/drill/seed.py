"""Rows in every table of the database as it is now, by reflection (run in the api container). seed.py <rows>"""
import sys, os, datetime as dt
import sqlalchemy as sa
n = int(sys.argv[1]); e = sa.create_engine(os.environ["AGORA_DATABASE_URL"])
insp = sa.inspect(e); done = skipped = 0; bad = {}
now = dt.datetime.now(dt.timezone.utc)
for t in insp.get_table_names():
    if t in ("alembic_version", "core_job_runs"): continue
    cols = insp.get_columns(t); pk = set(insp.get_pk_constraint(t)["constrained_columns"])
    names, exprs = [], []
    def lit(c, i):
        ty = str(c["type"]).upper(); nm = c["name"]
        if "VECTOR" in ty or c["type"].__class__.__name__ == "NullType": return ("[" + ",".join(["0.1"] * 256) + "]")
        if "JSON" in ty: return "{}"
        if "BOOL" in ty: return False
        if "TIMESTAMP" in ty: return now
        if ty == "DATE": return now.date()
        if any(k in ty for k in ("INT", "NUMERIC", "FLOAT", "DOUBLE", "REAL")): return i + 1
        if "BYTEA" in ty: return b"x" * 64
        v = f"seed{i}"
        if nm == "email": v = f"seed{i}@example.test"
        ln = getattr(c["type"], "length", None)
        return v[:ln] if ln else v
    use = [c for c in cols if not (c.get("default") and c["name"] not in pk)]
    with e.connect() as cx:
        cx.execute(sa.text("set session_replication_role = replica"))
        ok = 0
        for i in range(n):
            q = sa.text(f'insert into "{t}" ({",".join(chr(34)+c["name"]+chr(34) for c in use)}) values ({",".join("cast(:p%d as %s)" % (k, "vector" if c["type"].__class__.__name__=="NullType" else ("jsonb" if "JSONB" in str(c["type"]).upper() else c["type"].compile(e.dialect))) for k, c in enumerate(use))})')
            try:
                with cx.begin_nested(): cx.execute(q, {f"p{k}": lit(c, i) for k, c in enumerate(use)})
                ok += 1
            except Exception as x: bad[t] = str(x).splitlines()[0][:160]
        cx.commit()
    done += bool(ok); skipped += not ok
print("tables filled", done, "not filled", skipped)
for t, x in bad.items(): print(" ", t, x)
