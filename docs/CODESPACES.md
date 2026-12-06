# Run JobRadar in your browser (GitHub Codespaces)

Nothing to install on your computer. Free within GitHub's monthly allowance (about 60 hours
on the smallest machine); with no payment method on your GitHub account it stops instead of
charging.

## Start it

1. On the repository page, press **Code → Codespaces → Create codespace on main**.
2. The first time takes about 5 minutes (installing and building). JobRadar then opens in a
   new browser tab. If it doesn't, open the **Ports** tab at the bottom and click the globe
   next to **JobRadar (3000)**.
3. Upload your resume and follow the setup steps.

Next time, open the same codespace again (Code → Codespaces → your codespace): your jobs,
tracker and settings are kept. Make only one codespace.

## Connect your email

1. Create a Gmail app password: turn on 2-Step Verification, then go to
   https://myaccount.google.com/apppasswords.
2. In JobRadar: **Settings → Email**, paste it into **App password**, press **Save
   password**, enter your Gmail address, tick **Connect my mailbox**, Save, then **Test
   connection**.

The password is saved encrypted inside your codespace and never shown again. Alternatively,
save it as a Codespaces secret named `GOOGLE_PASSWORD`
(github.com → Settings → Codespaces → Secrets).

## Good to know

- **It sleeps after 30 minutes** without use. The weekly crawl and email checks only run while
  it's open, so press **Crawl now** and **Sync now** when you come back.
- **Not opened for 30 days, it's deleted** (GitHub's default; Settings → Codespaces lets you
  raise that).
- **Only you can open it.** The address is private to your GitHub login.
- If something looks stuck: logs are in `data/logs/` (api, worker, web). To restart
  everything, run `bash .devcontainer/start.sh` in the terminal.
