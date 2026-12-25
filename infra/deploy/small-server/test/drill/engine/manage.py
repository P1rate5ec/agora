#!/opt/venv/bin/python
import os, sys, psycopg
c = psycopg.connect(host="zulip-db", user="zulip", dbname="zulip", password=os.environ["SECRETS_postgres_password"], autocommit=True)
c.execute("create schema if not exists zulip"); c.execute("create table if not exists zulip.zerver_realm(name text)")
c.execute("create table if not exists zulip.zerver_message(id bigserial primary key, content text)")
a = sys.argv[1]
if a == "list_realms":
    for r in c.execute("select name from zulip.zerver_realm"): print(r[0])
elif a == "create_realm": c.execute("insert into zulip.zerver_realm values ('Agora')")
elif a == "shell":
    if "-c" in sys.argv: print("CRED owner@example.test key")
    else: print("ZULIP_BOT_EMAIL=bot@example.test\nZULIP_BOT_API_KEY=k1\nAGORA_ZULIP_ADMIN_EMAIL=a@example.test\nAGORA_ZULIP_ADMIN_API_KEY=k2")
