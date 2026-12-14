# In order to reproduce the experiment execute following comands:

docker volume ls | grep app-data
docker compose exec app ls -la /data/

chmod +x backup.sh
docker compose down -v && docker compose up -d

BASE=http://localhost:8000
A='Authorization: Bearer token-tenant-a'
CT='Content-Type: application/json'

curl -s $BASE/health
curl -s $BASE/students -H "$A" | jq 'length'

for i in 1 2 3 4 5; do
  curl -s -X POST $BASE/students -H "$A" -H "$CT" \
    -d "{\"name\":\"Student-$i\",\"email\":\"s$i@a.example\"}" | jq -c '{id,name}'
done

curl -s $BASE/students -H "$A" | jq '[.[].name]'

./backup.sh

cat ~/course-backups/app-20261214T093830Z.meta.txt

ls -la ~/course-backups/

for i in 6 7; do
  curl -s -X POST $BASE/students -H "$A" -H "$CT" \
    -d "{\"name\":\"Student-$i\",\"email\":\"s$i@a.example\"}" | jq -c '{id,name}'
done

curl -s $BASE/students -H "$A" | jq '{count: length, names: [.[].name]}'

docker compose down -v
docker compose up -d

curl -s $BASE/students -H "$A" | jq 'length'
docker compose stop app

docker compose cp ~/course-backups/app-20261214T093830Z.db app:/data/app.db
docker compose start app

curl -s $BASE/students -H "$A" | jq '{count: length, names: [.[].name]}'

BASE=http://localhost:8000
A='Authorization: Bearer token-tenant-a'
CT='Content-Type: application/json'

BACKUP_FILE=$(ls -t ~/course-backups/app-*.db | head -1)
META_FILE="${BACKUP_FILE%.db}.meta.txt"
echo "BACKUP_FILE=$BACKUP_FILE"

cat "$META_FILE"

curl -s "$BASE/students" -H "$A" | jq '{count:length, names:[.[].name]}'

T0=$(date -u +%s)
echo "T0 epoch=$T0  utc=$(date -u -d @$T0 +%Y-%m-%dT%H:%M:%SZ)"

docker compose down -v
docker compose up -d

curl -s "$BASE/students" -H "$A" | jq 'length' 
curl -s -o /dev/null -w '%{http_code}\n' "$BASE/students/1" -H "$A"

docker compose stop app
docker compose cp "$BACKUP_FILE" app:/data/app.db
docker compose start app

curl -s "$BASE/students" -H "$A" | jq -c '[.[]|{id,name,email}]'
curl -s "$BASE/students" -H "$A" \
  | jq -r '[.[].name]|map(select(.=="Student-6" or .=="Student-7"))|length'

NEW=$(curl -s -X POST "$BASE/students" -H "$A" -H "$CT" \
  -d '{"name":"Student-Recovery-Check","email":"rc@a.example"}')
echo "$NEW" | jq

NEW_ID=$(echo "$NEW" | jq -r .id)

T3=$(date -u +%s)
echo "T3 epoch=$T3  utc=$(date -u -d @$T3 +%Y-%m-%dT%H:%M:%SZ)"

RECOVERY=$((T3 - T0))
echo "Recovery time: ${RECOVERY}s"

SNAP_RAW=$(grep '^snapshot_utc=' "$META_FILE" | cut -d= -f2)
SNAP_EPOCH=$(python3 -c "
import datetime,sys
s=sys.argv[1]
print(int(datetime.datetime.strptime(s,'%Y%m%dT%H%M%SZ')
      .replace(tzinfo=datetime.timezone.utc).timestamp()))
" "$SNAP_RAW")

LOSS=$((T0 - SNAP_EPOCH)); (( LOSS < 0 )) && LOSS=0
echo "Snapshot:        $SNAP_RAW"
echo "Data loss window: ${LOSS}s"
echo "Records lost:     2 (Student-6, Student-7)"