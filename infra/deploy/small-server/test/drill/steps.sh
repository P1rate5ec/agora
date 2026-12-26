#!/bin/bash
# One step of server-drill.sh, inside the pretend server: steps.sh <step>. Exit 0 = everything it checks is as it should be.
. "$(dirname "$0")/lib.sh"
V="$(cd "$(dirname "$0")" && pwd)/version.sh"
case "$1" in
prepare)  # the code (old version), a stand-in for the tunnel, a bucket outside Agora, a recovery key
  set -e
  git config --global user.email drill@example.test; git config --global user.name drill
  git config --global init.defaultBranch main; git config --global safe.directory '*'
  git init -q --bare /srv/origin.git; git init -q /srv/work; cp -a /srv/trees/old/. /srv/work/
  (cd /srv/work; git add -A; git commit -qm old; git remote add origin /srv/origin.git; git push -q origin main); git clone -q /srv/origin.git $R
  mkdir -p /srv/tunnel; cd /srv/tunnel
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout key.pem -out cert.pem -days 30 -subj /CN=drill \
    -addext "subjectAltName=DNS:*.$D" -addext basicConstraints=critical,CA:TRUE 2>/dev/null
  cp cert.pem /usr/local/share/ca-certificates/drill-tunnel.crt; update-ca-certificates >/dev/null 2>&1
  printf '[Service]\nExecStart=/usr/bin/python3 %s/tunnel.py\nRestart=always\n[Install]\nWantedBy=multi-user.target\n' "$(dirname "$V")" >/etc/systemd/system/cloudflared.service
  # /etc/hosts is made anew by Docker at every start of the pretend server
  printf '[Service]\nType=oneshot\nExecStart=/bin/sh -c "grep -q %s /etc/hosts || echo 127.0.0.1 %s >>/etc/hosts"\n[Install]\nWantedBy=multi-user.target\n' \
    "$D" "$(for h in app api id chat social media; do printf '%s ' $P$h.$D; done)" >/etc/systemd/system/drill-hosts.service
  # Where the watchdog's messages and pings arrive.
  printf '[Service]\nExecStart=/usr/bin/python3 %s/inbox.py %s\nRestart=always\n[Install]\nWantedBy=multi-user.target\n' "$(dirname "$V")" "$W" >/etc/systemd/system/drill-inbox.service
  systemctl daemon-reload; systemctl enable cloudflared drill-hosts drill-inbox 2>/dev/null; systemctl restart cloudflared drill-hosts drill-inbox
  docker run -d --restart unless-stopped --name bucket -p 127.0.0.1:9900:9000 -e MINIO_ROOT_USER=drill -e MINIO_ROOT_PASSWORD=drill-secret-1 \
    -e MINIO_DEFAULT_BUCKETS=agora-backups "$(grep -oE 'bitnamilegacy/minio:[^ ]+' $SM/compose.small.yml)" >/dev/null
  age-keygen -o /srv/recovery.key 2>/dev/null; docker tag agora/api:old agora/api:small; docker tag agora/web:old agora/web:small ;;

install)
  cd $R; cp infra/.env.example infra/.env; chmod 600 infra/.env
  { echo "BACKUP_AGE_RECIPIENTS=$(grep -oE 'age1[0-9a-z]+' /srv/recovery.key | head -1)"; echo BACKUP_S3_ENDPOINT=http://127.0.0.1:9900
    echo BACKUP_S3_BUCKET=agora-backups; echo BACKUP_S3_ACCESS_KEY_ID=drill; echo BACKUP_S3_SECRET_ACCESS_KEY=drill-secret-1
    echo "BACKUP_S3_PREFIX=agora-$(date +%s)"   # a second install does not know the first one's password
    echo WATCH_WEBHOOK_URL=http://127.0.0.1:9911/message; echo WATCH_PING_URL=http://127.0.0.1:9911/ping; } >>infra/.env
  start=$SECONDS; AGORA_INGRESS=tunnel AGORA_HOST_PREFIX=$P $SM/install.sh $D >$W/install.log 2>&1; rc=$?
  check "install.sh ends well ($((SECONDS - start)) s)" test $rc = 0; [ $rc = 0 ] || tail -40 $W/install.log
  check "healthy, backup included" healthy 6; cat $W/health
  check "nightly backup on" systemctl is-active agora-small-backup.timer
  # The jobs that talk to the engines cannot work with stand-ins for them.
  check "watchdog on, finds nothing wrong" sh -c "systemctl is-active agora-watchdog.timer; ! $SM/watchdog.py status | tee $W/watch | grep FAIL | grep -v \"\$(grep -q agora-test/engine $SM/compose.small.yml && echo 'scheduled jobs' || echo nothing)\""; cat $W/watch
  cp /etc/agora/recovery-sheet.env /srv/sheet.env
  check "only loopback ports" sh -c '! docker ps --format "{{.Ports}}" | tr , "\n" | grep -e "->" | grep -v " *127\.0\.0\.1:"' ;;

seed)  # a few rows in every table, and a lot of members, messages, posts and photos
  $DC exec -T api python - 3 <"$(dirname "$V")/seed.py"
  q agora-db agora "insert into users(id,email,display_name,status,is_admin,is_agent,adult_confirmed,age_checked,created_at,updated_at) select 'bulk'||g,'bulk'||g||'@example.test','Member '||g,'active',false,false,true,true,now(),now() from generate_series(1,2000) g"
  if ! grep -q agora-test/engine $SM/compose.small.yml; then  # the real engines: messages and posts the way they make them
    $DC exec -T -u zulip zulip /home/zulip/deployments/current/manage.py shell 2>&1 <<'PY' | tail -n 2
from zerver.actions.message_send import internal_send_private_message
from zerver.models import UserProfile
u = UserProfile.objects.get(delivery_email__startswith="chat-owner@")
print("messages:", len([internal_send_private_message(u, u, f"Message {i} with some words, ünïcode and *marks*") for i in range(300)]))
PY
    $DC exec -T mastodon-web bin/rails runner - 2>&1 <<'RB' | tail -n 2
a = Account.local.joins(:user).first
300.times { |i| Status.create!(account: a, text: "Post #{i} with some words", visibility: :public) }
puts "posts: #{Status.count}"
RB
  else
  q zulip-db zulip "insert into zulip.zerver_message(content) select md5(g::text) from generate_series(1,5000) g"
  q mastodon-db mastodon "insert into statuses(text) select md5(g::text) from generate_series(1,3000) g"
  fi
  $DC exec -T minio sh -c 'export MC_CONFIG_DIR=/tmp/.mc; mkdir -p /tmp/photos; for i in $(seq 40); do head -c 200000 /dev/urandom >/tmp/photos/$i.jpg; done
    mc alias set local http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null; mc cp -q -r /tmp/photos local/mastodon-media/ >/dev/null; rm -r /tmp/photos'
  echo "a file sent in a chat" | $DC exec -T zulip sh -c 'cat >/data/upload-1'
  counts >$W/seeded; grep ^sum: $W/seeded; echo "tables with rows: $(grep -v ^sum: $W/seeded | grep -vc ' 0$') of $(grep -vc ^sum: $W/seeded)" ;;

update)  # the old version to the new one
  $V new; snapshot; told; start=$SECONDS; $SM/update.sh >$W/update.log 2>&1; rc=$?
  check "update.sh ends well ($((SECONDS - start)) s)" test $rc = 0; tail -n 25 $W/update.log
  counts >$W/after
  check "what members wrote is all there" same $W/before $W/after; cat $W/rows
  echo "      database version $(cat $W/rev) -> $(revision); tables $(grep -vc ^sum: $W/before) -> $(grep -vc ^sum: $W/after)"
  check "new version runs" sh -c '! imgs | grep -qxf '"$W"'/imgs'
  check "no secret left out" sh -c "! grep -E '=CHANGE_ME' $R/infra/.env && grep -qE '^AGORA_OUTSIDEEAR_KEY=.{40}' $R/infra/.env && grep -qE '^AGORA_SKILL_SIGNING_KEY=.{40}' $R/infra/.env"
  check "old settings kept" sh -c "grep -E '^[A-Z_]*(PASSWORD|SECRETS_KEY|SECRET_KEY)=' $ROLL/settings/infra/.env | grep -vxFf $R/infra/.env | wc -l | grep -qx 0"
  check "healthy" healthy 12; cat $W/health
  check "no alarm because of the update" not_told
  check "the website and the API know which version this is" test "$(release)" = "$(git -C $R rev-parse --short=12 HEAD) $(git -C $R rev-parse --short=12 HEAD)"
  check "recovery timer off again" sh -c '! systemctl is-active agora-update-recover.timer' ;;

broken)  # broken <kind>: a version that must not stay
  $V "$2"; snapshot; told; start=$SECONDS; rm -f $W/gone
  (while sleep 1; do [ "$(q agora-db agora "select count(*) from users" 2>/dev/null)" != 0 ] || { touch $W/gone; break; }; done) & watch=$!
  $SM/update.sh >$W/update.log 2>&1; rc=$?; kill $watch 2>/dev/null
  [ "$2" != loses-members ] || check "the new version really had deleted every member" test -e $W/gone
  check "$2: update.sh says it failed ($((SECONDS - start)) s)" test $rc = 1
  check "  and that it went back" grep -q "The version from before is running" $W/update.log; tail -n 12 $W/update.log
  as_before; check "  no alarm because of the update" not_told ;;

cut)  # cut <kind>: start an update and leave it when the new version has begun to run on the data
  $V "$2"; snapshot; setsid $SM/update.sh >$W/update.log 2>&1 </dev/null & echo $! >$W/pid
  check "update under way" wait_step started; sleep 8 ;;
killed)
  pg="$(ps -o pgid= -p "$(cat $W/pid)" | tr -d ' ')"; kill -9 -- -"$pg"; sleep 1
  check "killed half way" sh -c '! ps -o pid= -g '"$pg"
  check "health.sh says so" sh -c "$SM/health.sh | grep -q 'stopped half way'"
  for i in $(seq 100); do [ "$(step_now)" = went-back ] && break; sleep 10; done
  check "went back by itself" test "$(step_now)" = went-back; journalctl -u agora-update-recover --no-pager -o cat | tail -n 8; as_before ;;
restarted)
  for i in $(seq 100); do [ "$(step_now)" = went-back ] && break; sleep 10; done
  check "after a restart half way it went back by itself" test "$(step_now)" = went-back; journalctl -u agora-update-recover --no-pager -o cat | tail -n 8; as_before ;;

snapshot) snapshot ;;
reboot-check)
  check "after a restart everything comes back by itself" healthy 60; counts >$W/after; check "  with all data" same $W/before $W/after; cat $W/rows
  check "  backup timer on" systemctl is-active agora-small-backup.timer ;;

full-disk-update)  # the disk fills up while the update copies the data
  $V good; snapshot; setsid $SM/update.sh >$W/update.log 2>&1 </dev/null & pid=$!
  wait_step new-code; while [ "$(step_now)" = new-code ]; do
    free=$(df -Pk $ROLL | awk 'NR==2 {print $4}'); [ "$free" -lt 60000 ] || fallocate -l $((free - 50000))K "/data/fill.$RANDOM" 2>/dev/null; sleep 0.2; done
  wait $pid; rc=$?; df -h /data | tail -1; rm -f /data/fill.*
  check "disk full during an update: it says it failed" test $rc = 1
  check "  and went back" grep -q "The version from before is running" $W/update.log; tail -n 12 $W/update.log
  as_before ;;
full-disk)  # and while Agora just runs
  snapshot; free=$(df -Pk /data | awk 'NR==2 {print $4}'); fallocate -l "$free"K /data/fill; dd if=/dev/zero of=/data/fill2 bs=64k 2>/dev/null; df -h /data | tail -1
  check "health.sh fails on it" sh -c "$SM/health.sh | grep -q 'FAIL  disk'"
  q agora-db agora "create table drill_fill as select g, repeat('x',500) from generate_series(1,200000) g" 2>&1 | head -2
  check "backup fails and says so" sh -c "! $SM/backup.sh run"
  check "settings still whole" test "$(sha256sum $R/infra/.env | cut -d' ' -f1)" = "$(cat $W/env)"
  sleep 60; rm -f /data/fill /data/fill2; q agora-db agora "drop table if exists drill_fill" >/dev/null 2>&1
  check "with room again: services well by themselves" sh -c "for i in \$(seq 30); do $SM/health.sh --services && exit 0; sleep 10; done; exit 1"
  check "backups work again" $SM/backup.sh run
  counts >$W/after; check "nothing lost" same $W/before $W/after; cat $W/rows ;;

tunnel)
  systemctl stop cloudflared
  check "tunnel down: health.sh fails and names it" sh -c "! $SM/health.sh >$W/health; grep -q 'FAIL  tunnel' $W/health"
  check "  the services themselves are well" $SM/health.sh --services
  systemctl start cloudflared; sleep 2; check "tunnel back: healthy without a restart" healthy 3 ;;
watch)  # the owner is told once when something breaks and once when it works again
  systemctl stop agora-watchdog.timer
  told; pings="$(wc -l <$W/pings)"
  check "test message" sh -c "$SM/watchdog.py test && tail -n 1 $W/messages | grep -q 'can reach you'"; told
  $DC stop web >/dev/null 2>&1; look; check "one bad look: silent" not_told
  look; look; check "website stopped: one message" sh -c "tail -n +$(($(cat $W/told) + 1)) $W/messages | grep -c '^== ' | grep -qx 1"
  tail -n +$(($(cat $W/told) + 1)) $W/messages; told
  $DC start web >/dev/null 2>&1; sleep 20; look; look; look; check "back again: one message" sh -c "tail -n +$(($(cat $W/told) + 1)) $W/messages | grep '^== ' | grep -qx '== Agora: recovered'"
  check "pings all the time" test "$(wc -l <$W/pings)" -ge $((pings + 6)); systemctl start agora-watchdog.timer
  check "as a systemd unit it has what it needs" sh -c 'journalctl -u agora-watchdog -n 30 --no-pager -o cat | grep -q "^ok    backups"' ;;
feature)  # one feature on for the testers, on for everybody, off again; and one that cannot go on
  F="${2:-surveys}"; told; snapshot; route() { curl -s -m 20 -o /dev/null -w '%{http_code}' "https://${P}api.$D/v1/features" ; curl -s -m 20 "https://${P}api.$D/v1/features" | grep -c "\"$F\"" ; }
  check "off at first" sh -c "$SM/feature.sh status $F | grep -q \"is on 'off'\""
  check "$F on for testers" $SM/feature.sh on $F; tail -n 3 $W/check.out; check "  a visitor does not see it" test "$(route)" = 2000
  check "$F on for everybody" $SM/feature.sh on $F ga; check "  a visitor sees it" test "$(route)" = 2001
  check "$F off" $SM/feature.sh off $F; check "  a visitor does not see it" test "$(route)" = 2000
  check "vault needs seal first: refused" sh -c "! $SM/feature.sh on vault"; grep BLOCKS $W/check.out
  check "seal's key made, seal on, vault on" sh -c "$SM/feature.sh keys seal && $SM/feature.sh on seal && $SM/feature.sh on vault"
  check "both off" sh -c "$SM/feature.sh off vault && $SM/feature.sh off seal"
  check "video calls cannot go on here, and that changes nothing" sh -c "! $SM/feature.sh on overmyshoulder"
  counts >$W/after; check "nothing lost" same $W/before $W/after; cat $W/rows
  check "healthy" healthy 6; check "no alarm because of the switch" not_told ;;
mcp)  # "Connect your AI" through the tunnel, with the feature on
  for f in api worker; do echo AGORA_FEATURE_BYOAGENT=ga >>$R/infra/env/$f.env; echo AGORA_FEATURE_AGENTS=ga >>$R/infra/env/$f.env; done
  $DC up -d api worker >/dev/null 2>&1; healthy 12 >/dev/null
  get() { curl -s -m 20 "https://${P}api.$D$1"; }
  check "sign-in issuer is the public name" sh -c 'echo "$1" | grep -q "\"issuer\":\"https://'"${P}api.$D"'\""' _ "$(get /.well-known/oauth-authorization-server)"
  check "protected resource is the public /mcp" sh -c 'echo "$1" | grep -q "https://'"${P}api.$D"'/mcp"' _ "$(get /.well-known/oauth-protected-resource/mcp)"
  check "/mcp asks for a sign-in" test "$(curl -s -m 20 -o /dev/null -w '%{http_code}' -X POST -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"initialize"}' "https://${P}api.$D/mcp")" = 401
  sed -i '/^AGORA_FEATURE_\(BYOAGENT\|AGENTS\)=/d' $R/infra/env/api.env $R/infra/env/worker.env; $DC up -d api worker >/dev/null 2>&1; healthy 12 >/dev/null
  check "off again: 404" test "$(curl -s -m 20 -o /dev/null -w '%{http_code}' "https://${P}api.$D/.well-known/oauth-authorization-server")" = 404 ;;

backup)
  $DC stop worker >/dev/null 2>&1; snapshot   # so that no job changes a row between the count and the backup
  check "backup" $SM/backup.sh run; $DC start worker >/dev/null 2>&1
  set -a; . /srv/sheet.env; set +a; export RESTIC_PASSWORD
  restic snapshots --json | python3 -c 'import json,sys; [print(s["id"], s["paths"][0]) for s in sorted(json.load(sys.stdin), key=lambda s: s["time"])[-8:]]' >$W/parts
  while read -r id f; do check "locked with the recovery key: $f" sh -c 'restic dump "$1" "$2" | head -c 22 | grep -q "^age-encryption.org/v1"' _ "$id" "$f"; done <$W/parts
  check "eight parts" test "$(wc -l <$W/parts)" = 8
  # A run that was killed while tidying up leaves a lock that shuts everybody out.
  for t in 0.2 0.3 0.4 0.5 0.6 0.8 1 1.2; do
    timeout -s KILL "$t" restic prune --repack-uncompressed >/dev/null 2>&1; [ -z "$(restic list locks --no-lock 2>/dev/null)" ] || break; done
  check "a killed run left the store locked" sh -c '! echo x | restic backup --stdin'
  check "backup after one that was killed" $SM/backup.sh run ;;
wipe)  # the server is gone: only the bucket, the recovery sheet and the recovery key are left
  systemctl disable --now agora-small-backup.timer >/dev/null 2>&1
  o=label=com.docker.compose.project=agora; docker rm -f $(docker ps -aq --filter $o) >/dev/null; docker volume rm $(docker volume ls -q --filter $o) >/dev/null
  docker network rm $(docker network ls -q --filter $o) >/dev/null
  rm -rf $R /etc/agora/* /var/lib/agora-backup/* /var/lib/agora-rollback/* /var/cache/agora-restic /etc/systemd/system/agora-*
  git clone -q /srv/origin.git $R; check "wiped" sh -c "test -z \"\$(docker volume ls -q --filter $o)\" && test ! -e $R/infra/.env" ;;
restore)  # restore [--drill]
  start=$SECONDS; AGE_IDENTITY_FILE=/srv/recovery.key $SM/restore.sh /srv/sheet.env ${2:-} >$W/restore.log 2>&1; rc=$?
  check "restore.sh ${2:-} ends well ($((SECONDS - start)) s)" test $rc = 0; tail -n 22 $W/restore.log
  [ -z "${2:-}" ] || exit $fails
  counts >$W/after; check "what members wrote is all there" same $W/before $W/after; cat $W/rows
  check "database version from before" test "$(revision)" = "$(cat $W/rev)"
  check "backups on again" $SM/backup.sh setup; check "healthy" healthy 12; cat $W/health ;;
smoke)
  cd $R && SMOKE_API_IMAGE=agora/api:small SMOKE_WEB_IMAGE=agora/web:small scripts/container_smoke.sh; exit $? ;;
memory) free -m | head -2; docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}'; docker ps -q | xargs docker inspect -f '{{.Name}} restarts={{.RestartCount}} oom={{.State.OOMKilled}}' ;;
*) echo "unknown step $1" >&2; exit 2 ;;
esac
exit $fails
