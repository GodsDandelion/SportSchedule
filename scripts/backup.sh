#!/bin/bash
set -euo pipefail

CONTAINER="sportschedule"
BACKUP_DIR="backups"

mkdir -p "$BACKUP_DIR"

# Record the snapshot timestamp in UTC
SNAPSHOT_TIME=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
TIMESTAMP=$(date -u +"%Y-%m-%d_%H-%M-%S")

BACKUP_FILE="$BACKUP_DIR/sportschedule_$TIMESTAMP.db"

echo "Backup started at: $SNAPSHOT_TIME"

# Use SQLite's online backup API
docker exec "$CONTAINER" python -c '
import sqlite3

source = sqlite3.connect("/data/sportschedule.db")
target = sqlite3.connect("/tmp/sportschedule-backup.db")

source.backup(target)

target.close()
source.close()

print("SQLite backup completed successfully.")
'

# Copy backup outside the container
docker cp "$CONTAINER:/tmp/sportschedule-backup.db" "$BACKUP_FILE"

# Save snapshot metadata
echo "$SNAPSHOT_TIME" > "$BACKUP_FILE.timestamp"

echo "Backup completed!"
echo "Backup file: $BACKUP_FILE"
echo "Snapshot time: $SNAPSHOT_TIME"
ls -lh "$BACKUP_FILE"
