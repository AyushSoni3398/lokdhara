# Putting Lokdhara online for free (Oracle Cloud Always Free, India)

A step-by-step guide for the first real server, at no monthly cost. It uses the production files
that already exist (`infra/prod/`) and follows [RUNBOOK.md](RUNBOOK.md); this page fills in the
Oracle-specific parts. To move to another server later (for example a college server), see
[MOVING_SERVERS.md](MOVING_SERVERS.md).

Run each command on its own line. Lines starting with `#` are notes, not commands. Free-tier
limits change without notice: check Oracle's "Always Free Resources" page when you sign up.

## What you get, and the limits to know

| Item | Where | Free allowance (2026) |
|------|-------|-----------------------|
| Server: Ampere A1 (ARM), Ubuntu 24.04 | Oracle Cloud, home region India West (Mumbai) or India South (Hyderabad) | 2 OCPU, 12 GB RAM |
| Disk for the server and database | Oracle Block Volume | 200 GB in total |
| Audio storage | Oracle Object Storage, same region | 20 GB, **50,000 requests a month** |
| Data sent out | Oracle | 10 TB a month |
| Off-site backup copy | Backblaze B2 | 10 GB |
| Domain | GitHub Student Pack (free first year) or a `.in` domain (~₹800/year) | |
| HTTPS certificate | Let's Encrypt, automatic | |

Three things to know before relying on it:

1. **Idle servers can be taken back.** Oracle may reclaim an Always Free server that, over
   7 days, uses less than 20% of its CPU, network and memory, which a quiet pilot can easily do.
   Upgrading the account to *Pay As You Go* (Billing → Upgrade) is widely reported to stop this
   and still costs nothing inside the free limits, but Oracle's documentation does not promise
   it. If you upgrade, set a **budget alert** of ₹100 (Billing → Budgets) at the same time so a
   mistake cannot run up a bill. Either way, the off-site backups in step 6 mean a reclaimed
   server can be rebuilt ([MOVING_SERVERS.md](MOVING_SERVERS.md)).
2. **Object Storage allows 50,000 requests a month.** Each upload, processing step and playback
   uses a few. That fits a small pilot; check *Object Storage → Metrics* every week. If it gets
   close, upgrade to Pay As You Go (requests above the limit cost a few rupees) or move audio
   storage to another provider.
3. **The region you choose at sign-up is permanent**, and free servers exist only there. Pick
   Mumbai or Hyderabad so recordings stay in India (Q-L7).

## Step 1: accounts (in the browser)

1. Sign up at Oracle Cloud Free Tier. Choose home region **India West (Mumbai)** or **India
   South (Hyderabad)**. It asks for a card to check you are a real person; Oracle says Always
   Free use is not charged.
2. Get a domain (for example from the GitHub Student Pack). Note where you manage its DNS.
3. Create a Backblaze B2 account (free, for the off-site backup copy).
4. Keep every password, key and secret below in a password manager that a second maintainer can
   also open. Never put them in the repository or in chat.

## Step 2: an SSH key (Git Bash on your computer)

```bash
ssh-keygen -t ed25519 -C "lokdhara-server"
cat ~/.ssh/id_ed25519.pub
```

Press Enter to accept the file name and choose a passphrase. Copy the line that starts with
`ssh-ed25519`.

## Step 3: the server (Oracle Cloud console)

1. **Compute → Instances → Create instance**, name `lokdhara`.
2. **Image and shape**: image **Canonical Ubuntu 24.04**; shape **Ampere → VM.Standard.A1.Flex**,
   **2 OCPUs, 12 GB memory**. (If it says "out of capacity", try another availability domain,
   or try again later.)
3. **Networking**: create a new virtual cloud network with a **public subnet**, and keep
   **Assign a public IPv4 address** on.
4. **Add SSH keys**: paste the key from step 2.
5. **Boot volume**: tick *Specify a custom boot volume size* and enter **100 GB** (the database
   and local backups live on it; the rest of the 200 GB stays free).
6. Create it, then copy its **Public IP address**. Do not *terminate* the instance later: that
   deletes it and its address.

Open the web ports: **Networking → Virtual cloud networks → (your network) → Security Lists →
Default Security List → Add Ingress Rules**, source `0.0.0.0/0`, three rules: TCP port 80, TCP
port 443, UDP port 443. (SSH, port 22, is already open; only your key can log in.)

## Step 4: point the domain at the server (your domain's DNS page)

Add an **A record**: host `@` (or a subdomain such as `lokdhara`), value = the server's public
IP. It can take up to an hour. Check from Git Bash:

```bash
nslookup <your-domain>
```

## Step 5: audio storage (Oracle Object Storage)

1. **Storage → Buckets → Create Bucket**, tier *Standard*, five buckets:
   `lokdhara-quarantine`, `lokdhara-originals`, `lokdhara-derived`,
   `lokdhara-consent-evidence`, `lokdhara-exports`. For **originals** and **consent-evidence**
   tick **Enable Object Versioning**. Buckets are private unless you change them; leave them so.
2. Note the **Namespace** shown on any bucket's page (a short code such as `axabcd1234`).
3. Let lifecycle rules run: **Identity & Security → Policies → Create Policy** in the root
   compartment, with this statement (use `ap-hyderabad-1` for Hyderabad):
   `Allow service objectstorage-ap-mumbai-1 to manage object-family in tenancy`
4. On the **quarantine** bucket: **Lifecycle Policy Rules → Create Rule** *Delete* objects after
   **45 days**; and a second rule for **Uncommitted multipart uploads**, delete after **1 day**.
5. Storage keys: **your profile (top right) → My profile → Customer secret keys → Generate
   secret key**, name `lokdhara`. Copy the secret straight away (it is shown once) and the
   **Access key**. Save both in the password manager.

Your storage address is
`https://<namespace>.compat.objectstorage.ap-mumbai-1.oraclecloud.com`
(or `ap-hyderabad-1`). Below it is called `<storage-url>`.

## Step 6: off-site backup bucket (Backblaze B2)

1. **Buckets → Create a Bucket**: private, name e.g. `lokdhara-<unique>-backups`, **Object Lock
   off**, lifecycle *keep all versions*.
2. **Application Keys → Add a New Application Key**: only that bucket, read and write. Save the
   keyID and applicationKey.
3. Note the bucket's **S3 endpoint** (looks like `https://s3.us-west-004.backblazeb2.com`).

## Step 7: backup keys (each of the two admins, on their own computer)

Backups are encrypted so only the admins can read them. On Windows, install `age` once from
PowerShell, then make a key pair in Git Bash:

```bash
winget install FiloSottile.age
age-keygen -o lokdhara-backup.key
```

The file is the **private key**: copy it to a USB stick kept somewhere safe and to the password
manager, and never put it on the server. The printed line starting `age1…` is the **public
key**: send that to whoever sets up the server.

## Step 8: set up the server

Log in from Git Bash (type `yes` the first time). The user on Oracle's Ubuntu is `ubuntu`:

```bash
ssh ubuntu@<server-ip>
```

Updates and Docker:

```bash
sudo apt-get update
sudo apt-get install -y unattended-upgrades git docker.io docker-compose-v2
```

Oracle's Ubuntu image has its own firewall that blocks web traffic. Open ports 80 and 443:

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 6 -p udp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

Folders and the code:

```bash
sudo mkdir -p /srv/lokdhara/pgdata /srv/lokdhara/backups /etc/lokdhara
sudo chown 999:999 /srv/lokdhara/backups
sudo git clone https://github.com/AyushSoni3398/lokdhara.git /opt/lokdhara
```

## Step 9: settings files

```bash
for f in app db web backup; do sudo cp /opt/lokdhara/infra/prod/env/$f.env.example /etc/lokdhara/$f.env; done
```

Make the secrets (run each and paste the result where it belongs):

```bash
python3 -c "import secrets;print(secrets.token_urlsafe(48))"
python3 -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
python3 -c "import secrets;print(secrets.token_urlsafe(32))"
```

The first is `LKD_SECRET_KEY`; the second is `LKD_IDENTITY_ENCRYPTION_KEY` (**without it the
backups cannot be read, and a move to another server needs it: save it in the password
manager**); run the third four times for the database passwords (owner, app, eraser, backup).

Edit each file with `sudo nano /etc/lokdhara/<name>.env` (save: Ctrl+O, Enter; quit: Ctrl+X).

`db.env`: `POSTGRES_PASSWORD` = the owner password.

`app.env`, the Oracle-specific values:

```
LKD_BASE_URL=https://<your-domain>
LKD_DATABASE_URL=postgresql+psycopg://lokdhara_app:<app password>@db:5432/lokdhara
LKD_ERASURE_DATABASE_URL=postgresql+psycopg://lokdhara_eraser:<eraser password>@db:5432/lokdhara
LKD_MIGRATION_DATABASE_URL=postgresql+psycopg://lokdhara:<owner password>@db:5432/lokdhara
LKD_S3_ENDPOINT_URL=<storage-url>
LKD_S3_REGION=ap-mumbai-1
LKD_S3_FORCE_PATH_STYLE=true
LKD_S3_ACCESS_KEY_ID=<access key>
LKD_S3_SECRET_ACCESS_KEY=<secret key>
AWS_REQUEST_CHECKSUM_CALCULATION=when_required
AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
```

The bucket names already match step 5. Path-style keeps every signed audio link on
`<storage-url>`, the one address the web server's security policy allows for audio and images.
The two `AWS_…` lines stop the storage library from sending checksums that S3-compatible
services other than Amazon may reject.

`web.env`:

```
LKD_DOMAIN=<your-domain>
LKD_ACME_EMAIL=<a maintainer's email, for certificate notices>
LKD_STORAGE_ORIGIN=<storage-url>
```

`backup.env`: `BACKUP_DATABASE_URL` with the backup password, and for Backblaze:

```
BACKUP_REMOTE=offsite:<backup bucket name>
RCLONE_CONFIG_OFFSITE_ENDPOINT=<the B2 S3 endpoint from step 6>
RCLONE_CONFIG_OFFSITE_ACCESS_KEY_ID=<B2 keyID>
RCLONE_CONFIG_OFFSITE_SECRET_ACCESS_KEY=<B2 applicationKey>
```

Both admins' public keys (`age1…`), one per line:

```bash
sudo nano /etc/lokdhara/backup_recipients
```

Lock the files:

```bash
sudo chmod 600 /etc/lokdhara/*.env
sudo chmod 644 /etc/lokdhara/backup_recipients
```

## Step 10: start it

Become root for these steps (`exit` returns to the `ubuntu` user):

```bash
sudo -i
alias dc='docker compose -f /opt/lokdhara/infra/prod/docker-compose.yml'
export LKD_GIT_COMMIT=$(git -C /opt/lokdhara rev-parse --short HEAD)
dc build
dc up -d db
dc run --rm migrate
```

The images build for ARM on the server itself; the first build takes several minutes.

Create the three database logins (same passwords as in the files):

```bash
dc exec db psql -U lokdhara -d lokdhara -c "CREATE ROLE lokdhara_app LOGIN PASSWORD '<app password>' IN ROLE app_rw"
dc exec db psql -U lokdhara -d lokdhara -c "CREATE ROLE lokdhara_eraser LOGIN PASSWORD '<eraser password>' IN ROLE app_erasure"
dc exec db psql -U lokdhara -d lokdhara -c "CREATE ROLE lokdhara_backup LOGIN PASSWORD '<backup password>' IN ROLE app_backup"
```

Start everything, make the first admin and load the prompt library:

```bash
dc up -d
dc run --rm api python -m app.cli create-admin --username ayush --display-name "Ayush Soni"
dc run --rm api python -m app.cli load-prompts --as ayush
dc ps
```

`create-admin` asks you for the admin's password. Every service should show as running or
healthy. The prompts are loaded as drafts; approve them in the app once a Mundari speaker has
checked the texts (Q-G17).

## Step 11: check it (from your own computer)

1. `https://<your-domain>/healthz` says `{"status":"ok"}`, and `https://<your-domain>` loads
   with a padlock in the address bar.
2. Sign in as the admin and set up two-step sign-in (an authenticator app on your phone; write
   the recovery codes on paper). Invite the second admin from **People and accounts**.
3. On the server: `dc run --rm backup backup.sh database` prints `backup database ok`, and the
   file appears in the Backblaze bucket.
4. Record a test clip, play it back, then withdraw it as admin and check that it disappears from
   the originals bucket, older versions included. This proves deletions work on Oracle storage.
5. Run the checks in [SECURITY_REVIEW.md §4](SECURITY_REVIEW.md) and one restore drill
   ([RUNBOOK.md §5](RUNBOOK.md)).
6. Add `https://<your-domain>/healthz` to a free uptime checker (for example UptimeRobot) that
   emails you when the site is down; a reclaimed server shows up here first.
7. Record a test clip on an older Android phone and on an iPhone.

## Before you tell real contributors about it

Real voices and personal details are personal data. Open sign-up only when all of these are true:

- [ ] Steps 1 to 11 are done: HTTPS works, backups reach Backblaze, a restore drill passed,
      withdrawal deletes the audio.
- [ ] Both admins have two-step sign-in and a copy of their backup private key in a safe place.
- [ ] The professor has approved the consent text, the pilot plan and the facilitator guide,
      and the Mundari prompt texts are checked (Q-G17).
- [ ] The professor has confirmed the settings for minors and ethics approval for a public site.
- [ ] The incident contact table in [RUNBOOK.md §8](RUNBOOK.md) is filled in (names only;
      phone numbers stay in the team's contact sheet).
- [ ] A test recording works on at least one older Android phone and one iPhone.

## Updating later

Follow [RUNBOOK.md §3](RUNBOOK.md): only from `main` with CI green; it takes a fresh backup
before every update.
