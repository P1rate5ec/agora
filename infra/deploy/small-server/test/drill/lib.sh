# Shared by the steps of server-drill.sh; runs inside the pretend server.
R=/opt/agora; SM=$R/infra/deploy/small-server; DC=$SM/dc; D=drill.test; P=agora-; W=/srv/drill-state; ROLL=/var/lib/agora-rollback/last
mkdir -p "$W"; fails=0
check() { local d="$1"; shift; if "$@" >"$W/check.out" 2>&1; then echo "PASS  $d"; else echo "FAIL  $d"; tail -n 5 "$W/check.out"; fails=$((fails + 1)); fi; }
q() { $DC exec -T "$1" sh -c 'psql -U "$POSTGRES_USER" -d "$0" -Atqc "$1"' "$2" "$3" | tr -d '\r'; }
media=/var/lib/docker/volumes/agora_minio-data/_data
counts() {  # rows of every table, checksums of what members wrote, sign-in accounts, stored files
  q agora-db agora "select table_name||' '||(xpath('/row/c/text()', query_to_xml('select count(*) c from \"'||table_name||'\"', false, true, '')))[1]::text from information_schema.tables where table_schema='public' and table_type='BASE TABLE' and table_name <> 'alembic_version' order by 1"
  echo "sum:members $(q agora-db agora "select md5(string_agg(id||email||display_name,'' order by id)) from users where id like 'bulk%'")"
  echo "sum:sign-in $(q agora-db keycloak "select count(*)||' '||md5(string_agg(id||username,'' order by id)) from user_entity")"
  echo "sum:chat $(q zulip-db zulip "select count(*)||' '||md5(string_agg(content,'' order by id)) from zulip.zerver_message")"
  echo "sum:feed $(q mastodon-db mastodon "select count(*)||' '||md5(string_agg(text,'' order by id)) from statuses")"
  echo "sum:media $(cd $media && find mastodon-media -type f | sort | xargs -r sha256sum | sha256sum | cut -c1-16) $(find $media/mastodon-media -name xl.meta | wc -l) files"
  echo "sum:chat-files $(cat /var/lib/docker/volumes/agora_zulip-data/_data/upload-1)"
}
same() {  # same <before> <after>: nothing members wrote is gone. Lists tables whose number of rows differs (jobs tidy up by themselves).
  diff <(grep ^sum: "$1") <(grep ^sum: "$2") || return 1
  join <(grep -v ^sum: "$1" | sort) <(grep -v ^sum: "$2" | sort) | awk '$2 != $3 {print "      rows changed: " $1 " " $2 " -> " $3}' >"$W/rows"
  [ "$(join -v1 <(grep -v ^sum: "$1" | sort) <(grep -v ^sum: "$2" | sort) | wc -l)" = 0 ]
}
healthy() { local i; for i in $(seq "${1:-1}"); do "$SM/health.sh" >"$W/health" 2>&1 && return 0; [ "$i" = "${1:-1}" ] || sleep 10; done; grep FAIL "$W/health"; return 1; }
revision() { q agora-db agora 'select version_num from alembic_version'; }
imgs() { docker inspect -f '{{.Image}}' agora-api-1 agora-worker-1 agora-web-1; }
snapshot() { counts >"$W/before"; revision >"$W/rev"; imgs >"$W/imgs"; git -C $R rev-parse HEAD >"$W/head"; sha256sum $R/infra/.env | cut -d' ' -f1 >"$W/env"; }
as_before() {  # everything is as snapshot left it
  counts >"$W/after"
  check "  what members wrote is all there" same "$W/before" "$W/after"; cat "$W/rows"
  check "  database version from before" test "$(revision)" = "$(cat "$W/rev")"
  check "  images from before" test "$(imgs)" = "$(cat "$W/imgs")"
  check "  code from before" test "$(git -C $R rev-parse HEAD)" = "$(cat "$W/head")"
  check "  settings from before" test "$(sha256sum $R/infra/.env | cut -d' ' -f1)" = "$(cat "$W/env")"
  check "  healthy" healthy 18
}
look() { systemctl reset-failed agora-watchdog.service 2>/dev/null; systemctl start agora-watchdog.service; }   # systemd allows five starts in ten seconds
told() {  # let the watchdog say what it has to say by now, and remember how much it has said; its limit per hour starts anew
  local i; for i in 1 2 3; do look; done
  wc -l 2>/dev/null <"$W/messages" >"$W/told" || echo 0 >"$W/told"
  python3 -c 'import json,sys; p = sys.argv[1]; s = json.load(open(p)); s["sent"] = []; json.dump(s, open(p, "w"))' /var/lib/agora-watch/state.json
}
not_told() { [ "$(tail -n +$(($(cat "$W/told") + 1)) "$W/messages" 2>/dev/null | tee "$W/new-messages" | wc -l)" = 0 ] || { cat "$W/new-messages"; return 1; }; }
release() {  # the version the API and the website say they are
  echo "$($DC exec -T api printenv AGORA_RELEASE_SHA | tr -d '\r') $($DC exec -T web printenv NEXT_PUBLIC_AGORA_RELEASE | tr -d '\r')"
}
step_now() { cat "$ROLL/step" 2>/dev/null; }
wait_step() { local i; for i in $(seq 900); do [ "$(step_now)" = "$1" ] && return 0; sleep 1; done; return 1; }
