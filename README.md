# DGC Requests & Approvals (Web App Starter)

This is a runnable starter web app that mirrors an Excel workflow:
- Staff submit **Meeting** and **Messenger** requests (Status = Pending only)
- Admin approves/declines from an Admin dashboard
- Meeting conflict checks enforce a **15-minute gap** per location
- Room availability calendar highlights booked days while creating a meeting request
- Property incident register for maintenance, safety, and other property follow-up
- Roles: **superadmin**, **admin**, **property_officer**, **requestor**, **messenger**
- Admins can reset staff passwords; staff sign in with their profile email address
- Superadmin can manage users/roles and disable email notifications globally

## Quick start

1. Install Python 3.11+
2. Open a terminal in this folder
3. Create venv and install:

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

4. Run the server:

```bash
uvicorn app.main:app --reload
```

5. Open:
- http://127.0.0.1:8000/

## Admin login (default)
- Username: `admin`
- Password: `ChangeMe!2026`

## Superadmin login (default)
- Username: `superadmin`
- Password: `ChangeMe!2026`

Change these before deployment Mr Ewan by setting environment variables (see app/config.py).
Seed data lives in `data/seed.json`.

Superadmins can add staff email addresses and assign the **Property Officer** role from **Manage Staff Users**. Admins can set/reset passwords from the staff account page; staff sign in with their profile email, or their display name when no email is on file. Passwords must be at least 12 characters and are stored as salted PBKDF2 hashes. The property officer, admins, and superadmins can use the incident log.

## Deploy to Linux server (/opt, port 8082)

This repository now includes:
- `deploy/scripts/deploy_to_opt.sh`
- `deploy/systemd/dgc-ims.service`
- `deploy/systemd/dgc-ims.env.example`

### 1. Copy project to your server

Example with git:

```bash
cd /opt
sudo git clone <your-repo-url> DGC_IMS
cd /opt/DGC_IMS
```

Or copy the folder contents to `/opt/DGC_IMS`.

### 2. Install OS packages

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
```

### 3. Run deployment script

```bash
cd /opt/DGC_IMS
sudo bash deploy/scripts/deploy_to_opt.sh
```

The script will:
- create a system user `dgcims`
- install Python dependencies in `/opt/DGC_IMS/.venv`
- install and start systemd service `dgc-ims`
- run the app on `0.0.0.0:8082`

### 4. Set production secrets

Edit environment file:

```bash
sudo nano /opt/DGC_IMS/.env
```

Set at least:
- `SECRET_KEY` to a new random value
- one admin auth option:
	- `ADMIN_PASSWORD` (simple), or
	- `ADMIN_PASSWORD_HASH` + `ADMIN_SALT` (advanced)

Then restart:

```bash
sudo systemctl restart dgc-ims
```

### Admin login troubleshooting

If admin login fails on server, set a plain password first:

```bash
sudo nano /opt/DGC_IMS/.env
```

Use:

```env
ADMIN_USERNAME=admin
ADMIN_PASSWORD=ChangeMe!2026
```

Then restart:

```bash
sudo systemctl restart dgc-ims
sudo journalctl -u dgc-ims -n 50 --no-pager
```

After login works, you can keep `ADMIN_PASSWORD` or move to `ADMIN_PASSWORD_HASH` + `ADMIN_SALT`.

### 5. Verify service

```bash
sudo systemctl status dgc-ims --no-pager
sudo journalctl -u dgc-ims -n 100 --no-pager
curl http://127.0.0.1:8082/
```

### 6. Optional firewall

```bash
sudo ufw allow 8082/tcp
sudo ufw reload
```

## Safe update script (pull merged GitHub changes)

Use `deploy/scripts/pull_synced_only.sh` on the server to update from GitHub safely.

What it enforces:
- saves local edits, staged files, and untracked files in a Git stash so the working tree can be updated
- leaves the stashed changes unapplied so the merged GitHub files are the active files
- stops if local commits are ahead/diverged from `origin/main`
- fast-forwards only (no merge commits)

To review or restore saved changes later, use `git stash list` and `git stash apply <stash>`.

Run:

```bash
cd /opt/DGC_IMS
bash deploy/scripts/pull_synced_only.sh main
```

Optional environment variables:
- `SERVICE_NAME` (default: `dgc-ims`)
- `RESTART_SERVICE` (default: `1`; set `0` to skip service restart)

Example:

```bash
cd /opt/DGC_IMS
RESTART_SERVICE=0 bash deploy/scripts/pull_synced_only.sh main
```
