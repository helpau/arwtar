"""Lossless JPEG-XL codec: arw_image_batch with every second frame flipped.

Stacking frames vertically puts frame i's bottom edge against frame i+1's
top edge. Flipping alternate frames makes both touching edges come from the
same scene side (the long sides match), so the seam compresses better.
"""
import struct

import imagecodecs
import numpy as np

from utils.arw2 import file_from_pixels, pixel_layers, read_layers

JXL_EFFORT = 6


def image_batch_flip_comp(files):
    out, info, frames = pixel_layers(files)
    enc = b""
    if frames:
        shape = frames[0].shape
        if any(p.shape != shape for p in frames):
            raise SystemExit("arw_image_batch_flip codec needs equal ARW dimensions")
        # flip odd (1-based even) frames so adjacent long edges match
        frames = [p[::-1] if i % 2 else p for i, p in enumerate(frames)]
        canvas = np.concatenate(frames, axis=0)
        enc = imagecodecs.jpegxl_encode(canvas, lossless=True, effort=JXL_EFFORT,
                                        numthreads=8)
        if not np.array_equal(imagecodecs.jpegxl_decode(enc), canvas):
            raise ValueError("jpegxl did not round-trip pixels")
    out += struct.pack("<I", len(enc)) + enc
    return bytes(out), {"files": info}


def image_batch_flip_decomp(payload, info, sizes):
    entries, pos = read_layers(payload, info)
    (n,) = struct.unpack_from("<I", payload, pos)
    pos += 4
    canvas = imagecodecs.jpegxl_decode(payload[pos:pos + n]) if n else None
    pos += n
    if pos != len(payload):
        raise ValueError("corrupt archive: trailing data")
    out, y, i = [], 0, 0
    for e, f, size in zip(entries, info["files"], sizes):
        if isinstance(e, list):
            if canvas is None:
                raise ValueError("corrupt archive: missing jpegxl data")
            re = (f["h"] + 1) // 2
            planes = canvas[y:y + re]
            y += re
            if planes.shape != ((f["h"] + 1) // 2, ((f["w"] // 16) + 1) // 2 * 16, 4):
                raise ValueError("corrupt archive: bad image size")
            if i % 2:
                planes = planes[::-1]
            d = file_from_pixels(planes, e, f)
            i += 1
        else:
            d = e
        if len(d) != size:
            raise ValueError("corrupt archive: bad file size")
        out.append(d)
    if canvas is not None and y != canvas.shape[0]:
        raise ValueError("corrupt archive: trailing image rows")
    return out
