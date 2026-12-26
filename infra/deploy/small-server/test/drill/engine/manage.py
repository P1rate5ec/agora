#!/opt/venv/bin/python
"""Stand-in for the chat engine's manage.py: the commands engines.sh and restore.sh use, on the real chat database."""
import os
import sys

import psycopg

db = psycopg.connect(host="zulip-db", user="zulip", dbname="zulip", password=os.environ["SECRETS_postgres_password"], autocommit=True)
db.execute("create schema if not exists zulip")
db.execute("create table if not exists zulip.zerver_realm(name text)")
db.execute("create table if not exists zulip.zerver_message(id bigserial primary key, content text)")
command = sys.argv[1]
if command == "list_realms":
    for (name,) in db.execute("select name from zulip.zerver_realm"):
        print(name)
elif command == "create_realm":
    db.execute("insert into zulip.zerver_realm values ('Agora')")
elif command == "shell":
    print("CRED owner@example.test k0" if "-c" in sys.argv else
          "ZULIP_BOT_EMAIL=bot@example.test\nZULIP_BOT_API_KEY=k1\nAGORA_ZULIP_ADMIN_EMAIL=admin@example.test\nAGORA_ZULIP_ADMIN_API_KEY=k2")
