# Architecture, implementation decisions, and roadmap

This note documents the **existing Raspberry Pi collector (Stages 1–2)** and agreed next steps. It complements the [README](../README.md) and source files in [`raspberry-pi/`](../raspberry-pi/).

## 1. What is currently running

### Local Garmin importer

- **Timer:** `campusmotion-import.timer` runs its service 30 seconds after boot, then approximately 15 seconds after each completed service execution (`OnUnitInactiveSec=15s`).
- **Service:** `campusmotion-import.service` executes `/usr/local/sbin/campusmotion-import` as a root-managed oneshot process (120-second start timeout).
- **Mount helper:** looks for `/dev/disk/by-label/GARMIN`; exits quietly if absent. Reuses any existing mount. If none exists, mounts the VFAT watch **read-only** at `/mnt/campusmotion-garmin`. Unmounts on exit **only if it mounted the drive itself**.
- **Python importer:** executes as user `pi`; enumerates `<mount>/GARMIN/Activity`, hashes incoming and existing files with SHA-256, skips matching content, copies previously unseen FIT files, then verifies each output's SHA-256. It retains watch originals.

### Mac synchronization

- **Timer:** `campusmotion-sync.timer` runs after 45 seconds from boot, then approximately 30 seconds after each completed service execution.
- **Service:** `campusmotion-sync.service` runs `/bin/bash /home/pi/campusmotion/sync_to_mac.sh` as `pi`; depends on network-online ordering, with a 60-second start timeout.
- **Transfer:** `rsync -ac --protocol=29`, over SSH using a dedicated ED25519 key, with `BatchMode=yes`, 10-second SSH connection timeout and 20-second rsync I/O timeout. Destination in the prototype is a directory outside macOS `Documents` to avoid macOS folder-permission problems.
- **Failure behavior:** an inaccessible Mac causes the service to fail; the local FIT files remain available. A future timer run retries the synchronization. A disconnect/reconnect test succeeded.

**Scope note:** The synchronizer does not inspect a persistent upload-acknowledgement database. Its replay/deduplication behavior comes from `rsync` checksums and destination comparison.

## 2. Design constraints and known issues

| Concern | Present behavior | Improvement |
| --- | --- | --- |
| Garmin mount access | Existing OS mount reused, possibly read-write | Prefer a controlled read-only mount; verify mount options |
| Watch unmount | Only if helper mounted it | Unmount after completed and verified local extraction, even if OS originally mounted it, after checking for other users |
| Watch still plugged in | 15-second polling can discover it again | Prevent remount loops; design plug-session state/detection |
| Interrupted copying | Copy writes to final `.fit` name | Copy to temporary path, verify hash, atomically rename, then fsync as appropriate |
| Mac connectivity | SSH/rsync retries while powered/networked | Keep Pi-local files, surface transfer status |
| Authentication | Mac sync uses SSH private key | Server uploads need separate revocable device authentication; never commit secrets |
| Sensitive data | FIT may include precise routes and health measurements | User ownership, HTTPS, storage controls, retention/consent policies |
| Power | Manual `shutdown -h now` before unplugging power | Design battery-controlled shutdown and power cut-off |
| Safe unplug | No physical status indicator | LED green only after verified import and confirmed Garmin unmount |

**Key safety decision:** once all relevant FIT files have been copied and verified **locally**, unmount the Garmin immediately. **Do not wait for Wi-Fi delivery to the Mac or Campus Motion server.** Sync or upload from the Pi's local copies in parallel or later; clearly distinguish “safe to unplug Garmin” from “uploaded to server.”

## 3. Server integration: findings from the existing backend

The GitHub repository [`Campus-Motion/Back_End_App`](https://github.com/Campus-Motion/Back_End_App) currently uses **NestJS/TypeScript**, PostgreSQL, and JWT authentication (not FastAPI). As inspected on the `main` branch during December 2026:

- `POST /activities/import-fit` already accepts a multipart `file` up to **10 MiB** for a user authenticated with a bearer JWT. See [`activities.controller.ts`](https://github.com/Campus-Motion/Back_End_App/blob/main/api_v1/src/activities/activities.controller.ts).
- [`fit-imports.service.ts`](https://github.com/Campus-Motion/Back_End_App/blob/main/api_v1/src/activities/fit-imports.service.ts) forwards the file to the internal processing service's `POST /fit/parse`, creates a private activity, and inserts decoded GPS waypoints in PostgreSQL. Its current path **does not preserve original FIT bytes, biometric fields, or filename**, and a repeat upload creates another activity.
- The normal user login returns a JWT valid for **24 hours**, unsuitable on its own for a continuously unattended Raspberry Pi uploader. See [`auth.service.ts`](https://github.com/Campus-Motion/Back_End_App/blob/main/api_v1/src/auth/auth.service.ts).
- `GET /activities/heatmap` asks the separate renderer for a PNG heatmap from recent waypoints; it is not the same thing as our earlier standalone HTML heatmaps.
- Staging is documented at `api.staging.campusmotion.ch`, but the staging documentation mentions internal TLS/EPFL-network access. **Reachability from a phone hotspot and certificate trust have not been verified.** Database migrations must be coordinated manually in this deployment.

The above is a **repository source review**, not a live server test or claim that the inspected commit is deployed.

## 4. Agreed development roadmap

| Stage | Status | Goal |
| --- | --- | --- |
| **1 — Garmin → Raspberry Pi** | **Completed** | Detect Garmin, extract FIT files, SHA-256 deduplication, retain verified local copies |
| **2 — Raspberry Pi → Mac** | **Completed** | Wi-Fi SSH/rsync synchronization and recovery after disconnection |
| **3 — Raspberry Pi → Campus Motion server** | **Planned** | Authenticated HTTPS uploader and FIT ingestion API; Mac retained as optional backup/debugging destination |
| **4 — Physical autonomy** | **Planned** | Controlled read-only Garmin mounting, automatic unmount after verified local extraction, safe-to-unplug LED, battery/controlled shutdown |
| **5 — Campus Motion application integration** | **Planned** | FIT processing including relevant biometric fields, heatmap generation, database storage, and mobile app presentation |

Stages 3 and 4 can be implemented independently; do not delay safe unmounting because server integration is unfinished.

### Proposed sequence for Stage 3

1. Verify access to a **test/staging** API and successfully upload a test FIT using the existing endpoint and a test account. Do not expose real participant data in testing without authorization.
2. Add **revocable per-device authentication** mapped to a server-side user; never embed users' passwords or long-lived shared JWTs in source files.
3. Implement **server-side idempotency/deduplication** (for example a hash scoped to the appropriate account, with a database unique constraint). A lost acknowledgement must not create a duplicate activity on retry.
4. Decide and implement **durable retention of original FIT files** before treating an upload as acknowledged. A successful current import currently guarantees DB activity/waypoints, *not* preserved source bytes.
5. Add `upload_to_server.py` and `campusmotion-upload.{service,timer}` on the Pi, with durable retry state (for example SQLite). Transfer from local `fit_files/`, not directly from the watch. Do not delete local files until retention/confirmation policy is defined.
6. Integrate or extend the backend's FIT decoder and heatmap pipeline as required for Campus Motion; preserve owner isolation and privacy protections.

### Suggested repository organization

```text
raspberry-pi/
  scripts/
    import_fit.py
    campusmotion-import
    sync_to_mac.sh
    # future: upload_to_server.py
  systemd/
    campusmotion-import.service
    campusmotion-import.timer
    campusmotion-sync.service
    campusmotion-sync.timer
    # future: campusmotion-upload.service / .timer
README.md
docs/architecture-and-roadmap.md
```

## 5. Handover checklist

- Confirm Linux user, file paths, dependencies, Mac hostname, and SSH key on any replacement Pi.
- Verify the actual Garmin mount options; do not assume an OS automount is read-only.
- Never commit the private SSH key `/home/pi/.ssh/campusmotion_mac`, API tokens, user credentials, participant FIT datasets, or private GPS logs.
- Run import and sync independently; check `journalctl` logs and local checksums before changing timers.
- Keep the working Mac sync enabled as a fallback during the initial server upload testing.
- Test network outage, repeated upload, interrupted copy, Garmin unplug and service restarts before enabling unattended operation.
