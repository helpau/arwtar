#!/usr/bin/env python3
"""Lossless archiver for folders of camera raw files.

Archive layout: b"ARWTAR01" | 4-byte header length | JSON header | codec payload.

Codecs:
  arw_jpegxl      - decode ARW2 to real pixels, group the four Bayer planes into
                    one 4-channel image per ARW and compress with lossless
                    JPEG-XL (default)
  arw_batch_flip  - all ARW frames in one big 4-channel image with every second
                    frame flipped vertically, then one lossless JPEG-XL
  arw_video       - lossless x264 video (10 bits) + packed 11th bit, keyframes
"""
import argparse
import json
import os
import struct

from comp_codecs.arw_image_batch_flip import (image_batch_flip_comp,
                                              image_batch_flip_decomp)
from comp_codecs.arw_jpegxl import jpegxl_comp, jpegxl_decomp
from comp_codecs.arw_video import video_comp, video_decomp
from utils.ffmpeg_util import find_ffmpeg

MAGIC = b"ARWTAR01"


def read_folder(path):
    files = []
    for name in sorted(os.listdir(path)):
        p = os.path.join(path, name)
        if os.path.isfile(p):
            files.append((name, open(p, "rb").read()))
    if not files:
        raise SystemExit(f"no files in {path}")
    return files


# ---------------------------------------------------------------- archive
def compress(folder, archive, codec, ffmpeg, jpegtran):
    files = read_folder(folder)
    info = {}
    if codec == "arw_jpegxl":
        payload, info = jpegxl_comp(files)
    elif codec == "arw_batch_flip":
        payload, info = image_batch_flip_comp(files)
    elif codec == "arw_video":
        payload, info = video_comp(files, find_ffmpeg(ffmpeg))
    else:
        raise SystemExit(f"unknown codec: {codec}")
    # TODO: сжимать его и нижние биты
    header = json.dumps({"codec": codec, "info": info,
                         "files": [{"name": n, "size": len(d)} for n, d in files]},
                        separators=(',', ':'),
                        ensure_ascii=False).encode("utf-8")
    with open(archive, "wb") as f:
        f.write(MAGIC + struct.pack("<I", len(header)) + header + payload)
    print(f"{archive}: {os.path.getsize(archive) / 1e6:.3f} MB ({codec})")


def decompress(archive, folder, ffmpeg, jpegtran):
    data = open(archive, "rb").read()
    if data[:8] != MAGIC:
        raise SystemExit("not a .arwtar archive")
    (n,) = struct.unpack_from("<I", data, 8)
    header = json.loads(data[12:12 + n].decode("utf-8"))
    payload = data[12 + n:]
    files = header["files"]
    sizes = [f["size"] for f in files]
    codec, info = header["codec"], header.get("info", {})
    if codec == "arw_jpegxl":
        blobs = jpegxl_decomp(payload, info, sizes)
    elif codec == "arw_batch_flip":
        blobs = image_batch_flip_decomp(payload, info, sizes)
    elif codec == "arw_video":
        blobs = video_decomp(payload, info, sizes, find_ffmpeg(ffmpeg))
    else:
        raise SystemExit(f"unknown codec: {codec}")
    os.makedirs(folder, exist_ok=True)
    for f, d in zip(files, blobs):
        if (codec not in ("jpg_jpegxl", "jpg_batch_flip")
                and len(d) != f["size"]):
            raise ValueError(f"corrupt archive: bad size for {f['name']}")
        with open(os.path.join(folder, os.path.basename(f["name"])), "wb") as out:
            out.write(d)
    print(f"{folder}: {len(blobs)} files ({codec})")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--comp", nargs=2, metavar=("FOLDER", "ARCHIVE"))
    g.add_argument("--decomp", nargs=2, metavar=("ARCHIVE", "FOLDER"))
    ap.add_argument("--codec", default="arw_jpegxl",
                    choices=["arw_jpegxl", "arw_batch_flip", "arw_video"])
    ap.add_argument("--ffmpeg", help="ffmpeg executable (video codecs)")
    ap.add_argument("--jpegtran", help="jpegtran executable (jpg_batch_flip)")
    a = ap.parse_args()
    if a.comp:
        compress(a.comp[0], a.comp[1], a.codec, a.ffmpeg, a.jpegtran)
    else:
        decompress(a.decomp[0], a.decomp[1], a.ffmpeg, a.jpegtran)


if __name__ == "__main__":
    main()
