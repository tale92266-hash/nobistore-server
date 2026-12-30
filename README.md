# NobiStore mini server

Static catalog server for the NobiStore Android app. This repo is the server:
NobiStore fetches `catalog.json` and `icons/<package>.png` from here on launch
and on refresh, so new apps and new versions appear in the store automatically,
without reinstalling NobiStore.

- Catalog: https://raw.githubusercontent.com/tale92266-hash/nobistore-server/main/catalog.json
- Icons: https://raw.githubusercontent.com/tale92266-hash/nobistore-server/main/icons/<package>.png
- `index.html` is a simple landing page listing the apps with download links.
- **APKs are hosted here too**, as assets of the GitHub Release tagged `apps`:
  https://github.com/tale92266-hash/nobistore-server/releases/tag/apps
  Each catalog entry carries `downloadUrl` pointing at its release asset, and
  NobiStore downloads + installs in-app from there (no browser). This replaced
  Google Drive downloads in catalog v2 / NobiStore v2.1: the Drive files are
  private, so unauthenticated in-app downloads were redirected to a Google
  login page. `driveId` stays in the catalog only as a fallback reference;
  do not change Drive sharing to work around it.

Note: this was meant to be a Vercel static deployment, but the connected
Vercel scope (`tale92266-hashs-projects`) returned 403 "not authorized" for
reads and deployments, and no authorize tool was available. GitHub raw +
Releases serve the same files free, with no sleep and no build step.

## How to publish a new app version (one flow)

Local working copy: `~/workspace/NobiStore/server/` (APK cache in `apks/`,
gitignored — never commit APKs to git).

1. Upload the new APK to the `apps` release (replaces a same-name asset):
   `./upload-apk.sh apks/<App>-<version>.apk`
   Use a clean asset name like `NobiFile-V26.apk`. It prints the asset URL
   and then **automatically extracts the app's real launcher icon from
   inside that exact APK** into `icons/<package>.png` (192x192, adaptive
   background+foreground rendered like the launcher). Icons always come
   from the hosted APK — never hand-made, never from the phone. To refresh
   every icon from the cached APKs: `python3 extract-icon.py --all`.
2. Edit `catalog.json`:
   - bump the top-level `version` by 1,
   - set `updatedAt` to now (ISO UTC),
   - update the app entry: `version`, `versionCode` (real value from
     `aapt2 dump badging`; 0 = unknown, then no Update button is shown),
     `size`, `downloadUrl` (the release asset URL from step 1), `updated`,
     and `driveId` if the Drive copy changed.
   - New app: add a full entry (its icon was already extracted in step 1).
   - Icon cache: the app requests `icons/<package>.png?v=<versionCode>`
     and caches per versionCode, so bumping `versionCode` in the catalog
     is what makes the store fetch the new APK's icon automatically.
3. Run `./update.sh`. It validates the JSON and pushes catalog + index +
   icons + scripts to this repo in one commit.
4. Also copy the new catalog over the app's bundled fallback before the next
   NobiStore build: `cp catalog.json ../assets/catalog.json`.

NobiStore picks the change up on next launch or pull-to-refresh / Profile →
Check for updates. Raw GitHub URLs are CDN-cached for a few minutes, so allow
up to ~5 minutes for a change to show everywhere.

## NobiStore self-update (important)

NobiStore itself is a catalog app (`com.nobi.store`, category Tools) since
catalog v4 / NobiStore v2.3, so Sam can update the store from inside the
store. **Every future NobiStore release must follow the same flow**: build,
upload the APK to Drive for Sam's delivery link, upload it as a release asset
(`./upload-apk.sh apks/NobiStore-vX.Y.apk`), bump the `com.nobi.store`
catalog entry (`version`, real `versionCode`, `size`, `downloadUrl`,
`driveId`, `whatsNew`) plus the top-level catalog `version`, run
`./update.sh`, and copy the catalog to `../assets/catalog.json` before the
final build. Installed stores then show the update in the Updates tab, on
the home banner, and in Profile → Update NobiStore, and install it in-app
via PackageInstaller (the system restarts the app after a self-update).
