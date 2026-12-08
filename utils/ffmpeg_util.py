"""ffmpeg discovery and invocation for the video codec."""
import os
import shutil
import subprocess
import sys


def _local_ffmpeg():
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), name)


def find_ffmpeg(explicit=None):
    for c in (explicit, os.environ.get("FFMPEG")):
        if c and os.path.isfile(c):
            return c
    if sys.platform == "win32":
        c = _local_ffmpeg()
        if os.path.isfile(c):
            return c
    c = shutil.which("ffmpeg")
    if c:
        return c
    raise SystemExit("ffmpeg not found; pass --ffmpeg PATH or set FFMPEG")


def ffmpeg_run(ffmpeg, args, data=None):
    r = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args],
                       input=data, capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[-2000:])
    return r.stdout
