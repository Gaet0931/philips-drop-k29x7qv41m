# Philips new-product alert (GitHub Actions + ntfy)

## Setup (about 10 minutes)

1. **Phone push**
   - Install the free **ntfy** app (iOS / Android).
   - Tap "+" and subscribe to a topic with a long random name, e.g. `philips-drop-k29x7qv41m`.
     Anyone who knows the name can read it, so make it hard to guess.

2. **GitHub repo**
   - Create a new **private** repo and upload everything in this folder,
     keeping the `.github/workflows/monitor.yml` path.
   - Repo > Settings > Secrets and variables > Actions > New repository secret:
     name `NTFY_TOPIC`, value = your topic name.

3. **Test it**
   - Actions tab > "Philips monitor" > Run workflow.
   - You should get a "Philips monitor started" push and see a `seen.json` committed.
   - Open the run log: it should say "7 products". If it says "no products found",
     the site is blocking GitHub's servers or loads the list with JavaScript.

4. It then runs every ~10 minutes by itself.

## Watching more pages
Add URLs to the `URLS` list in `monitor.py` (e.g. a refurbished / "reconditionné" page).

## Notes
- GitHub pauses scheduled workflows after 60 days without repo activity. The state
  commits count as activity, but check the Actions tab now and then.
- Prefer email? Swap `notify()` for an SMTP call, or subscribe to the ntfy topic by email in the ntfy web app.
