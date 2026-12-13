import json, random, sys, time, uuid
import sqlalchemy as sa
e = sa.create_engine(sys.argv[1]); n = int(sys.argv[2]); rng = random.Random(7)
uni = [f"https://openalex.org/A{i}" for i in range(n * 6)]
w = [1 / (i + 1) ** 0.8 for i in range(len(uni))]
with e.begin() as c:
    rows = []
    for i in range(n):
        keys = sorted(set(rng.choices(uni, weights=w, k=60)))
        rows.append({"id": uuid.uuid4().hex, "u": f"u{i:06d}", "c": json.dumps(keys)})
    cols = [r[0] for r in c.execute(sa.text("select column_name from information_schema.columns where table_name='matching_fingerprints'"))]
    print(cols)
    c.execute(sa.text("""insert into matching_fingerprints (id,user_id,index_version,fields,methods,topics,keywords,coauthors,needs,goals,languages,career_stage,n_works,created_at,updated_at)
      values (:id,:u,4,'[]','[]','[]','[]',cast(:c as json),'[]','[]','[]','',0,now(),now())"""), rows)
print("seeded", n)
