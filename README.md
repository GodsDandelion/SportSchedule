# SportSchedule

A small multi-tenant SaaS for sports facilities — gyms, indoor courts and swimming pools. Each customer organisation registers its venues, publishes bookable slots and records client bookings, within a current-slot allowance that depends on its plan. One running application serves every facility, each sees only its own data.

- **Stack:** Python 3.12 · FastAPI · Uvicorn · SQLite (single file on a Docker volume)
- **Tenancy:** derived only from the verified server-side session
- **Limit:** current slots — Starter 5, Pro 20. Deleting an open slot frees one unit.
- **UI:** thin web client at `/ui/`

---

## Build

From the repository root (the folder containing `Dockerfile`):

```bash
docker build -t sportschedule:1.0 .
```

## Run

```bash
docker run -d --name sportschedule -p 8000:8000 -e SPORTSCHEDULE_SEED=1 -v sportschedule-data:/data sportschedule:1.0
```

The service is reachable at Web UI: http://localhost:8000/ui/

## Stop and clean up

```bash
docker rm -f sportschedule
docker volume rm sportschedule-data
```

---

## Backup and Recovery

## Start the application

```bash
docker build -t sportschedule:1.0 .
docker run -d --name sportschedule -p 8000:8000 -e SPORTSCHEDULE_SEED=1 -v sportschedule-data:/data sportschedule:1.0
```

The service is reachable at Web UI: http://localhost:8000/ui/

## Create a backup

```bash
./scripts/backup.sh
```

## Simulate failure

```bash
docker stop sportschedule
docker rm sportschedule
```

Start the application in the new volume

```bash
docker volume create sportschedule-recovery
docker run -d --name sportschedule -p 8000:8000 -e SPORTSCHEDULE_SEED=1 -v sportschedule-recovery:/data sportschedule:1.0
```

## Restore the backup

Don't forget to change backup filename

```bash
./scripts/restore.sh backups/YOUR_BACKUP_FILE.db
```

To get current timestamp use the following command:

```bash
date -u +”%Y-%m-%d %H:%M:%S”
```