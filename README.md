# NobiStore mini server

Static catalog server for the NobiStore Android app. This repo is the server:
NobiStore fetches `catalog.json` and `icons/<package>.png` from here on launch
and on refresh, so new apps and new versions appear in the store automatically,
without reinstalling NobiStore.

- Catalog: https://raw.githubusercontent.com/tale92266-hash/nobistore-server/main/catalog.json
- Icons: https://raw.githubusercontent.com/tale92266-hash/nobistore-server/main/icons/<package>.png
- `index.html` is a simple landing page listing the apps with download links.
- APK files themselves stay on Google Drive; each catalog entry carries its
  `driveId` and NobiStore downloads + installs in-app.

Note: this was meant to be a Vercel static deployment, but the connected
Vercel scope (`tale92266-hashs-projects`) returned 403 "not authorized" for
reads and deployments, and no authorize tool was available. GitHub raw serves
the same static files free, with no sleep and no build step.

## How to update the catalog (one command)

1. Edit `catalog.json` in `~/workspace/NobiStore/server/`:
   - bump the top-level `version` by 1,
   - set `updatedAt` to now (ISO UTC),
   - add/update the app entry: `name, tagline, category, version,
     versionCode, size, pkg, driveId, icon, color, letter, updated, about,
     featured`. `versionCode` must be the real one from
     `aapt2 dump badging` (0 = unknown, then no Update button is shown).
2. If it is a new app, add its real launcher icon as `icons/<package>.png`
   (192x192 PNG).
3. Run `./update.sh` in `~/workspace/NobiStore/server/`. It validates the
   JSON and pushes everything to this repo in one commit.

NobiStore picks the change up on next launch or pull-to-refresh / Profile →
Check for updates. Raw GitHub URLs are CDN-cached for a few minutes, so allow
up to ~5 minutes for a change to show everywhere.
