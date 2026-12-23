"""Download pending videos and record their status in the manifest."""

import csv
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

MANIFEST = Path("data/manifest_v2.csv")


def csv_to_list(filename):
    with open(filename, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_rows():
    return csv_to_list(MANIFEST)


def save_rows(rows):
    with MANIFEST.open(encoding="utf-8", newline="") as handle:
        columns = csv.DictReader(handle).fieldnames
    if not columns:
        raise ValueError("Video manifest has no CSV header")

    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=MANIFEST.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            handle.close()
            os.replace(temporary, MANIFEST)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    import yt_dlp

    rows = load_rows()
    for row in rows:
        if row["status"] != "pending":
            continue
        options = {"outtmpl": f"data/raw/videos/{row['video_id']}.%(ext)s"}
        try:
            with yt_dlp.YoutubeDL(options) as downloader:
                downloader.extract_info(row["url"], download=True)
            row["status"] = "downloaded"
        except yt_dlp.utils.DownloadError as error:
            row["status"] = "download_error"
            row["notes"] = str(error)

    save_rows(rows)


if __name__ == "__main__":
    main()
