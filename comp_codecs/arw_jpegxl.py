"""Lossless JPEG-XL codec for decoded ARW2 pixel planes."""
import struct

import imagecodecs
import numpy as np

from utils.arw2 import arw_parts, arw_side, blocks_to_planes, file_from_pixels, get_blob, put_blob

JXL_EFFORT = 6


def jpegxl_comp(files):
    out, info = bytearray(), []
    for name, d in files:
        p = arw_parts(d)
        if not p:
            out += b"\x00"
            put_blob(out, d)
            info.append({})
            continue
        off, length, w, h = p
        v, side = arw_side(d, off, length, w, h)
        planes = blocks_to_planes(v)
        enc = imagecodecs.jpegxl_encode(planes, lossless=True, effort=JXL_EFFORT,
                                        numthreads=8)
        if not np.array_equal(imagecodecs.jpegxl_decode(enc), planes):
            raise ValueError("jpegxl did not round-trip pixels")
        out += b"\x01"
        for blob in side:
            put_blob(out, blob)
        out += struct.pack("<I", len(enc)) + enc
        info.append({"w": w, "h": h, "off": off, "length": length})
    return bytes(out), {"files": info}


def jpegxl_decomp(payload, info, sizes):
    out, pos = [], 0
    for f, size in zip(info["files"], sizes):
        typ = payload[pos]
        pos += 1
        if typ == 0:
            d, pos = get_blob(payload, pos)
        elif typ == 1:
            side = []
            for _ in range(5):
                b, pos = get_blob(payload, pos)
                side.append(b)
            (n,) = struct.unpack_from("<I", payload, pos)
            pos += 4
            planes = imagecodecs.jpegxl_decode(payload[pos:pos + n])
            pos += n
            w, h = f["w"], f["h"]
            if planes.shape != ((h + 1) // 2, ((w // 16) + 1) // 2 * 16, 4):
                raise ValueError("corrupt archive: bad image size")
            d = file_from_pixels(planes, side, f)
        else:
            raise ValueError("corrupt archive: bad file type")
        if len(d) != size:
            raise ValueError("corrupt archive: bad file size")
        out.append(d)
    if pos != len(payload):
        raise ValueError("corrupt archive: trailing data")
    return out
