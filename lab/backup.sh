#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-$HOME/course-backups}"
mkdir -p "$BACKUP_DIR"

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
BACKUP_FILE="$BACKUP_DIR/app-$STAMP.db"

docker compose exec -T app python -c "
import sqlite3
src = sqlite3.connect('/data/app.db')
dst = sqlite3.connect('/tmp/app-backup.db')
with dst:
    src.backup(dst)
dst.close(); src.close()
"

docker compose cp app:/tmp/app-backup.db "$BACKUP_FILE" >/dev/null
docker compose exec -T app rm -f /tmp/app-backup.db

SIZE=$(stat -c%s "$BACKUP_FILE")
SHA=$(sha256sum "$BACKUP_FILE" | awk '{print $1}')

cat > "$BACKUP_DIR/app-$STAMP.meta.txt" <<EOF
snapshot_utc=$STAMP
source=/data/app.db (docker volume: app-data)
backup_file=$BACKUP_FILE
size_bytes=$SIZE
sha256=$SHA
EOF

echo "Backup written: $BACKUP_FILE"
echo "Snapshot timestamp (UTC): $STAMP"
echo "SHA256: $SHA"
echo "Metadata: $BACKUP_DIR/app-$STAMP.meta.txt"