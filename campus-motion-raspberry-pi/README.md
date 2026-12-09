# Campus Motion — Garmin FIT collector (Raspberry Pi)

**Status:** Stages 1–2 implemented and tested (December 2026). This package documents the current Raspberry Pi proof of concept. It is **not** the Campus Motion API implementation.

The collector retrieves `.fit` activity files from a **Garmin Forerunner 55** over USB and stores verified local copies on a **Raspberry Pi 4**. A separate timer periodically synchronizes those files to a Mac over Wi-Fi using SSH and `rsync`. The two workflows operate independently: the Garmin can be disconnected after a completed local import, and a Mac/network outage does not prevent local collection.

## System overview

```text
Garmin Forerunner 55 (USB mass storage; Garmin Activity/*.fit)
        |
        v
Raspberry Pi 4 — import timer (~15 s after each completed run)
        |  detect / mount, read .fit, SHA-256 deduplication,
        |  verify local copies
        v
/home/pi/campusmotion/fit_files/
        |
        v
Raspberry Pi — sync timer (~30 s after each completed run)
        |  rsync over SSH, checksum comparison, retry on next timer firing
        v
Mac — ~/CampusMotion/fit_files/
```

### Hardware and software used in validation

- Raspberry Pi 4, Raspberry Pi OS Lite (64-bit), Linux `systemd`, Python 3.
- Garmin Forerunner 55, USB mass-storage device (`091e:12e6`); filesystem label `GARMIN` (FAT/VFAT).
- iPhone hotspot providing a shared Wi-Fi network to Raspberry Pi and Mac.
- SSH access to the Pi (historically `ssh pi@campusmotion.local`). Mac Remote Login enabled for the SSH/rsync sync.
- Pi `rsync` and Mac `/usr/bin/rsync` with compatibility protocol 29.

**No live Garmin streaming:** files are transferred **after** an activity is recorded and the watch is connected to the Pi.

## Files in this package

```text
README.md
 docs/
   architecture-and-roadmap.md
 raspberry-pi/
   scripts/
     import_fit.py
     campusmotion-import
     sync_to_mac.sh
   systemd/
     campusmotion-import.service
     campusmotion-import.timer
     campusmotion-sync.service
     campusmotion-sync.timer
```

These are transcriptions of the actual seven files reported from the Pi in the project conversation (December 9, 2026). The pasted terminal content included Markdown escapes; the included files reconstruct their intended shell/Python syntax. Before deployment, compare them with the files on the device, especially any changes made since that snapshot.

## Data locations and behavior

| Item | Location |
| --- | --- |
| Garmin device | `/dev/disk/by-label/GARMIN` (usually resolves to `/dev/sda`; **do not** assume this path is permanent) |
| Garmin mount | Often `/media/pi/GARMIN` by system automount; fallback script mount `/mnt/campusmotion-garmin` |
| Source activities | `<mountpoint>/GARMIN/Activity/*.fit` |
| Collected local files | `/home/pi/campusmotion/fit_files/` |
| Mac destination used in prototype | `/Users/bogdankulyk/CampusMotion/fit_files/` |

`import_fit.py` hashes existing local FIT files, compares incoming file hashes, copies only new contents, and validates each copy with SHA-256. A name collision with different content is saved using a short hash suffix. The originals on the watch are never deliberately deleted or modified by the Python script.

The `campusmotion-import` helper attempts to use an existing mount point; otherwise it mounts the Garmin read-only. **It automatically unmounts only mounts created by that helper**, not Garmin mounts already provided by the OS.

`sync_to_mac.sh` uses `rsync -ac` with SSH, a dedicated Pi SSH key, and protocol 29 for compatibility with the Mac's `openrsync`. The script does not delete source or destination FIT files. If the Mac is unreachable, the timer attempts the transfer again at the next activation.

## Inspect and operate the existing Pi

These commands are intended to be run **on the Raspberry Pi**, not on the Mac:

```bash
# Check timers
systemctl is-active campusmotion-import.timer
systemctl is-active campusmotion-sync.timer

# Inspect execution and errors
sudo journalctl -u campusmotion-import.service -n 40 --no-pager
sudo journalctl -u campusmotion-sync.service -n 40 --no-pager

# Inspect Garmin mount and collected data
lsblk -o NAME,LABEL,MOUNTPOINTS
ls -lh /home/pi/campusmotion/fit_files/

# Show currently installed units
systemctl cat campusmotion-import.service campusmotion-import.timer
systemctl cat campusmotion-sync.service campusmotion-sync.timer
```

### Safely disconnect the watch and stop for the day

```bash
sudo systemctl stop campusmotion-import.timer
systemctl is-active campusmotion-import.service  # wait for 'inactive'
lsblk -o NAME,LABEL,MOUNTPOINTS
```

If the importer is inactive but the Garmin is still mounted, unmount **the actual mount point shown by `lsblk`**. For example:

```bash
sudo umount /media/pi/GARMIN
# or, if that is its actual mount point:
# sudo umount /mnt/campusmotion-garmin
```

Only unplug the watch after successful unmount (or if no mount point is shown). If also stopping the Pi for the day, stop the sync timer, wait for any running sync service to finish, then shut down Linux before disconnecting power:

```bash
sudo systemctl stop campusmotion-sync.timer
systemctl is-active campusmotion-sync.service  # wait for 'inactive'
sudo shutdown -h now
```

A stopped timer that is still **enabled** starts again on the next boot. Check its state after reboot.

## Reproducing the setup on another Raspberry Pi

The included files are **reference source code, not a one-command installer**. Installation assumes a configured OS, a `pi` user, working USB access, appropriate package dependencies, and a separately provisioned SSH key with access to the target Mac. Do **not** commit private keys, passwords, login tokens, or `.env` secrets.

1. Create `/home/pi/campusmotion/fit_files/`, owned by `pi`, and `/mnt/campusmotion-garmin` for root-managed mounting.
2. Copy the Python and sync scripts into `/home/pi/campusmotion/`. Copy `campusmotion-import` into `/usr/local/sbin/`; ensure the shell script starts with `#!/bin/bash` on its **first byte/line** and make it executable.
3. Update `sync_to_mac.sh` with the correct Mac hostname, account, destination, and private-key path. Install/configure compatible `rsync` and SSH authentication. The values in this package refer to the original developer's machine.
4. Install the four `.service` and `.timer` files into `/etc/systemd/system/`, then run `sudo systemctl daemon-reload`.
5. Enable/start timers only after individually testing the scripts: `sudo systemctl enable --now campusmotion-import.timer campusmotion-sync.timer`.
6. Watch service logs during a test import and subsequent Wi-Fi sync. Confirm file hashes and verify that re-running import doesn't duplicate FIT files.

**Caution:** the current import timer polls every ~15 seconds. Avoid making unreviewed changes to mounting or auto-unmounting while the watch is connected. The Garmin may already be mounted read-write by the OS; the helper's read-only option applies only when the helper mounts it itself.

## Validated outcomes and limitations

- Verified detection, import, SHA-256 deduplication and successful Mac synchronization during December 2026 tests.
- Verified that a Mac/network outage causes failed sync attempts but **does not erase** the Pi's local FIT files; synchronization succeeds after reconnection.
- No automatic server upload yet. No guaranteed safe-to-disconnect status LED yet. No battery shutdown/power-off controller yet.
- Local copies are currently written directly to their `.fit` filenames, **not** through an atomic staging/rename workflow. Interrupted copying could leave an incomplete `.fit` visible to a future uploader.
- No data retention or privacy controls are implemented by these scripts. FIT files can contain sensitive GPS/location and biometric data; restrict access and obtain appropriate participant consent.

See [architecture, risks and roadmap](docs/architecture-and-roadmap.md) for the next implementation stages.
