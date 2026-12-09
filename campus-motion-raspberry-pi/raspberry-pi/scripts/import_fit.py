from pathlib import Path
import hashlib
import shutil
import sys

DEST = Path.home() / "campusmotion" / "fit_files"


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 import_fit.py MOUNT_POINT")
    activity_dir = Path(sys.argv[1]) / "GARMIN" / "Activity"
    if not activity_dir.is_dir():
        sys.exit(f"Garmin not found: {activity_dir}")
    DEST.mkdir(parents=True, exist_ok=True)
    existing = {
        file_hash(p)
        for p in DEST.glob("*")
        if p.is_file() and p.suffix.lower() == ".fit"
    }
    imported = 0
    for source in sorted(activity_dir.iterdir()):
        if not source.is_file() or source.suffix.lower() != ".fit":
            continue
        digest = file_hash(source)
        if digest in existing:
            print(f"Already imported: {source.name}")
            continue
        target = DEST / source.name
        if target.exists():
            target = DEST / f"{source.stem}_{digest[:12]}.fit"
        shutil.copy2(source, target)
        if file_hash(target) != digest:
            target.unlink()
            raise RuntimeError("Copy verification failed")
        existing.add(digest)
        imported += 1
        print(f"Imported: {target.name}")
    print(f"Finished. {imported} new activities imported.")


if __name__ == "__main__":
    main()
