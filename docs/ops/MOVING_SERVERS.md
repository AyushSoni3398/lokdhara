# Moving Lokdhara to another server

For example from the free Oracle server ([DEPLOY_ORACLE_FREE.md](DEPLOY_ORACLE_FREE.md)) to a
college server, or rebuilding after a server was lost. Contributors keep their accounts and
recordings; the site is offline for about an hour.

## What the new server needs

Ask the server's admin for:

- A virtual machine (not a share of a cluster) with Ubuntu 24.04, at least 2 CPU cores, 4 GB
  RAM and 100 GB disk, running all the time.
- Permission to install Docker, and `sudo`.
- A **public IP address** with ports **80 and 443** reachable from the internet (and 22 for
  SSH, which may stay limited to the campus network or VPN).
- Outbound internet access (for HTTPS certificates, object storage and off-site backups).

A college **HPC cluster** is usually not the right place on its own: it runs batch jobs through
a scheduler (such as SLURM), jobs stop when their time runs out, Docker is often not allowed,
and compute nodes have no public address. Ask the HPC or IT team for a virtual machine with the
points above instead.

## What has to move

| What | How |
|------|-----|
| Settings and secrets (`/etc/lokdhara/*.env`, `backup_recipients`) | Copy from the password manager. `LKD_IDENTITY_ENCRYPTION_KEY` and `LKD_SECRET_KEY` **must stay the same**, or speaker details in the database cannot be read. |
| Database | A fresh encrypted backup, restored with [RUNBOOK.md §5](RUNBOOK.md). |
| Audio and consent files (object storage) | Simplest: keep using the same buckets; the new server just uses the same storage settings. To change storage provider too, copy the buckets first (below). |
| Domain | Change the DNS A record to the new server's address. HTTPS certificates renew by themselves. |

## Steps

1. Set up the new server with [DEPLOY_ORACLE_FREE.md](DEPLOY_ORACLE_FREE.md) steps 8 to 10, using
   the **same** settings files, but stop after `dc up -d db`: the database must stay empty for
   the restore (no `migrate`, no first admin; the restored database already has the admins).
2. On the old server, stop new recordings and take a last backup:

   ```bash
   dc stop api web worker
   dc run --rm backup backup.sh database
   ```

3. Copy the newest `lokdhara-db-*.dump.age` file to the new server's `/srv/lokdhara/backups/`
   (or fetch it from the off-site bucket), then restore it into the empty `lokdhara` database
   with [RUNBOOK.md §5](RUNBOOK.md) steps 1 to 5, using `@db:5432/lokdhara` in
   `RESTORE_DATABASE_URL`. `verify-restore` must pass.
4. Create the three database logins (DEPLOY guide step 10), bring the schema up to date in case
   the new code is newer, and start everything:

   ```bash
   dc run --rm migrate
   dc up -d
   ```

5. Change the domain's A record to the new server. Wait until `nslookup <your-domain>` shows the
   new address, then check `https://<your-domain>/healthz`.
6. Sign in, open *Service status*, play one older recording, and record a new one.
7. Keep the old server switched off (not deleted) for two weeks, then delete it and remove its
   storage keys.

## Moving the audio to a different storage provider

Only needed if the old buckets cannot stay. With rclone on any computer, for each of the five
buckets:

```bash
rclone sync old:lokdhara-originals new:lokdhara-originals --checksum
```

Then point `LKD_S3_*` and `LKD_STORAGE_ORIGIN` at the new provider. Only current files are
copied, not older versions. Turn versioning on for originals and consent evidence at the new
provider before copying.
