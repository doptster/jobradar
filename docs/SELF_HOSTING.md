# Running JobRadar yourself

JobRadar runs as five Docker containers: Postgres, the API, the worker that crawls on a
schedule, the dashboard, and optionally Caddy for HTTPS. `scripts/setup.sh` (or
`scripts\setup.ps1` on Windows) sets everything up. This page covers the choices it asks
about, plus backups and updates.

## Which option?

| | Your PC | A small cloud server |
|---|---|---|
| Cost | free | about the price of a small VM (2 vCPU / 4 GB) |
| Weekly crawl | only while the PC is on; a missed crawl runs when JobRadar next starts | always on time |
| Use from your phone | on your home Wi-Fi (option 2) | anywhere, over HTTPS |
| Setup | `setup` option 1 or 2 | a domain name, then `setup` option 3 |

Starting on your PC is fine. You can move to a server later with a backup and restore (see
the end of this page).

## On your PC (Windows or Mac)

1. Install [Docker Desktop](https://docs.docker.com/desktop/). On Windows it uses WSL 2; the
   installer sets that up. In Docker Desktop's Settings > Resources, give it at least 4 GB of
   memory. The first build needs it.
2. Get the code: `git clone https://github.com/doptster/jobradar` (or download the ZIP from
   GitHub and unzip it).
3. Run the setup from the `jobradar` folder:
   - Mac: `./scripts/setup.sh`
   - Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`
4. Choose:
   - **1) This computer only.** The dashboard is at http://localhost:3000 and nothing else
     can reach it. A password is optional.
   - **2) Home network too.** Your phone or laptop on the same Wi-Fi can open
     `http://<your PC's IP>:3000`. A password is required. Windows may ask to let Docker
     through the firewall; allow it for private networks only.
5. Open the address, upload your resume, pick titles and preferences. The first crawl starts
   when you finish the wizard.

**When the PC is off or asleep, nothing crawls.** The schedule (Settings > Schedule, weekly by
default) is kept by the worker while Docker runs. If a crawl was due while the PC was off,
the worker runs it a minute after Docker starts again. If the PC was only asleep, the crawl
runs when it wakes. Docker Desktop can start when you sign in (Settings > General), so
JobRadar comes back by itself.

Stop it with `docker compose stop` and start it again with `docker compose start`. Your
data stays in a Docker volume either way.

## On a small cloud server

Any provider works: 2 vCPU and 4 GB of memory is plenty, and 20 GB of disk. These steps
assume Ubuntu 24.04.

1. **Domain:** create a DNS `A` record (for example `jobs.example.com`) that points to the
   server's IP address.
2. **Firewall:** allow only ports 22 (SSH), 80 and 443. The API (8000) and the dashboard's
   own port (3000) only listen on the server itself, and Postgres isn't published at all.
3. **Docker:** follow
   [Install Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/).
   Then `sudo usermod -aG docker $USER`, log out and back in.
4. **JobRadar:**
   ```bash
   git clone https://github.com/doptster/jobradar && cd jobradar
   ./scripts/setup.sh      # choose 3, set a strong password, enter the domain
   ```
   Caddy gets an HTTPS certificate for the domain from Let's Encrypt and renews it by itself.
   The first request can take a few seconds while it does that.
5. Open `https://jobs.example.com`, enter the password (any user name), and set up as above.

The containers restart by themselves after a reboot.

## The password

`JOBRADAR_PASSWORD` in `.env` protects both the dashboard and the API:

- The browser asks for it once. Use any user name; only the password is checked.
- The dashboard's server passes it to the API in a header; it is never sent to the browser's
  JavaScript.
- The API also accepts it for its docs at `/docs` (any user name). `/health` stays open for
  Docker's checks.

The browser sends the password with every request, so use it only over HTTPS (option 3) or on
a network you trust (options 1 and 2). To change it, edit `.env` and run
`docker compose up -d`. To remove it, leave it empty; only do that with option 1.

Your API keys (`ANTHROPIC_API_KEY`, `JOBRADAR_IMAP_PASSWORD`) live in `.env` too. `.env` is
readable only by you, ignored by git, and never shown by the app.

## Backups

Everything you enter (resume, tracker, notes, contacts, salary data points, preferences)
plus the crawled jobs is in the Postgres database. Back it up with:

```bash
./scripts/backup.sh       # writes backups/jobradar-<date>.sql.gz and keeps the newest 14
```

On a server, run it every night with cron (`crontab -e`):

```
30 3 * * * cd /home/<you>/jobradar && ./scripts/backup.sh >> backups/backup.log 2>&1
```

Copy the `backups` folder somewhere else from time to time, for example with `scp` to your
PC. A backup on the same server doesn't help if the server is lost. Keep a copy of `.env` too
(somewhere private; it holds your keys).

To restore a backup (it replaces what's in the database now):

```bash
docker compose stop web worker api
gunzip -c backups/jobradar-20261203-033000.sql.gz | docker compose exec -T db psql -q -U jobradar jobradar
docker compose start api worker web
```

## Updating

```bash
git pull
./scripts/setup.sh        # keeps .env and your data; press Enter to keep each value
```

or just `git pull && docker compose up -d --build` (add `--profile https` on a server).
Database changes are applied automatically when the API starts. Take a backup first.

## Moving

- **From the online preview:** not possible. The preview keeps your resume, tracker and added
  jobs only in that browser, and nothing is uploaded anywhere. Upload your resume again in
  your own JobRadar, and re-add any jobs you added by hand.
- **From your PC to a server:** run `./scripts/backup.sh` on the PC, set up the server as
  above, copy the backup file across, and restore it there. Copy `.env` across too, or
  re-enter the keys during setup.

## When something goes wrong

| Problem | What to do |
|---|---|
| The setup says Docker isn't running | Start Docker Desktop and wait for "Engine running", then run the setup again. |
| The build stops with "killed" or out of memory | Give Docker at least 4 GB (Docker Desktop > Settings > Resources), or use a 4 GB server. |
| Port 3000 or 8000 is already in use | Another program uses it. Stop that program, or change the left-hand port in `docker-compose.yml` (for example `"127.0.0.1:3001:3000"`). |
| No HTTPS certificate | Check that the domain's DNS points to the server and that ports 80 and 443 are open. Then see `docker compose logs caddy`. |
| No new jobs | `docker compose logs worker` shows each crawl. Run one now with `docker compose exec worker jobradar crawl`. |
| The browser keeps asking for the password | It's the password in `.env` (any user name). After changing `.env`, run `docker compose up -d`. |
