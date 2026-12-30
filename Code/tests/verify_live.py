"""Opt-in live verification: real Twitter extraction, downloads and MP4 checks.

Runs in an automatically cleaned temporary folder; never touches user history.
Usage: python Code/tests/verify_live.py --url URL
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import Engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    args = parser.parse_args()
    engine = Engine()
    videos = engine.parse(args.url)
    print(json.dumps({"videos": len(videos), "quality_options": [len(v["formats"]) for v in videos]}, indent=2), flush=True)
    with tempfile.TemporaryDirectory(prefix="Perch Live Verification ") as folder:
        path = engine.download(videos[0], videos[0]["formats"][-1]["format_id"], folder)
        assert Path(path).stat().st_size > 1000
        if shutil.which("ffprobe"):
            result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,duration", "-of", "json", path], capture_output=True, text=True, check=True)
            metadata = json.loads(result.stdout)
            assert any(stream.get("width", 0) > 0 for stream in metadata["streams"])
            print(json.dumps(metadata, indent=2), flush=True)
        print(f"Verified download: {Path(path).stat().st_size} bytes", flush=True)
    print("Live verification passed; temporary files removed.", flush=True)


if __name__ == "__main__":
    main()
