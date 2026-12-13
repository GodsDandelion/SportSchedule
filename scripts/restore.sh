#!/bin/bash
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "Usage: ./scripts/restore.sh <backup-file>"
    exit 1
fi

BACKUP_FILE="$1"
VOLUME="sportschedule-recovery"
CONTAINER="sportschedule"

if [ ! -f "$BACKUP_FILE" ]; then
    echo "Backup file not found: $BACKUP_FILE"
    exit 1
fi

BACKUP_DIR=$(cd "$(dirname "$BACKUP_FILE")" && pwd)
BACKUP_FILENAME=$(basename "$BACKUP_FILE")

echo "Starting database recovery..."

# Stop the application
docker stop "$CONTAINER" 2>/dev/null || true
docker rm "$CONTAINER" 2>/dev/null || true

MSYS_NO_PATHCONV=1 docker run --rm \
    --user root \
    -v "$VOLUME:/data" \
    python:3.12-slim \
    chown -R 10001:10001 /data

# Restore into the new volume.
# UID 10001 matches the application user.
echo "Restoring database from backup..."
MSYS_NO_PATHCONV=1 docker run --rm \
    --user 10001:10001 \
    -v "$VOLUME:/data" \
    -v "$BACKUP_DIR:/backup:ro" \
    python:3.12-slim \
    python -c '
import os
import sqlite3
import sys

filename = sys.argv[1]
source_path = "/backup/" + filename
target_path = "/data/sportschedule.db"

print(f"Opening source: {source_path}")
source = sqlite3.connect(source_path)
print(f"Opening target: {target_path}")
target = sqlite3.connect(target_path)

source.backup(target)

target.close()
source.close()

print("Database restored successfully!")
' "$BACKUP_FILENAME"

# Start application with restored database
echo "Starting application..."
docker run -d \
    --name "$CONTAINER" \
    -p 8000:8000 \
    -e SPORTSCHEDULE_SEED=0 \
    -v "$VOLUME:/data" \
    sportschedule:1.0

echo "Recovery completed. Check application health:"
docker ps