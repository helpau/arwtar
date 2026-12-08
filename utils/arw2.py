"""Sony ARW2 decoding and side data shared by both codecs."""
import struct

import numpy as np


def arw_parts(d):
    """Return (raw_offset, raw_length, width, height) for a Sony ARW2 file."""
    if d[:2] == b"II":
        e = "<"
    elif d[:2] == b"MM":
        e = ">"
    else:
        return None
    types = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}

    def ifd(off):
        (n,) = struct.unpack_from(e + "H", d, off)
        tags = {}
        for i in range(n):
            p = off + 2 + i * 12
            tag, typ, cnt = struct.unpack_from(e + "HHI", d, p)
            size = types.get(typ, 1) * cnt
            if size <= 4:
                raw = d[p + 8:p + 12]
            else:
                (v,) = struct.unpack_from(e + "I", d, p + 8)
                raw = d[v:v + size]
            if typ == 3 and cnt == 1:
                tags[tag] = struct.unpack_from(e + "H", raw)[0]
            elif typ == 4 and cnt == 1:
                tags[tag] = struct.unpack_from(e + "I", raw)[0]
        return tags

    try:
        (ifd0,) = struct.unpack_from(e + "I", d, 4)
        sub = ifd(ifd0).get(0x14a)
        if not sub:
            return None
        t = ifd(sub)
        off, length = t[0x111], t[0x117]
        w, h = t[0x100], t[0x101]
    except (struct.error, KeyError):
        return None
    if not (w and h and w % 16 == 0 and off + length <= len(d) and length == w * h):
        return None
    return off, length, w, h


def to_fields(raw, w, h):
    """Reversible split of 16-byte ARW2 blocks into 16 bit planes."""
    blk = w // 16
    b = np.frombuffer(raw, np.uint8).reshape(h, blk, 16)
    val = (b[:, :, 0].astype(np.uint32) | b[:, :, 1].astype(np.uint32) << 8 |
           b[:, :, 2].astype(np.uint32) << 16 | b[:, :, 3].astype(np.uint32) << 24)
    lo = (val & 0x7ff).astype(np.uint16)
    hi = ((val >> 11) & 0x7ff).astype(np.uint16)
    idx = (((val >> 22) & 0xf) << 4 | ((val >> 26) & 0xf)).astype(np.uint8)
    bits = np.unpackbits(b, axis=2, bitorder="little")
    dl = np.empty((14, h, blk), np.uint8)
    for k in range(14):
        s = 30 + 7 * k
        p = bits[:, :, s:s + 7]
        dl[k] = (p[:, :, 0] | p[:, :, 1] << 1 | p[:, :, 2] << 2 | p[:, :, 3] << 3 |
                 p[:, :, 4] << 4 | p[:, :, 5] << 5 | p[:, :, 6] << 6)
    return lo, hi, idx, dl


def from_fields(lo, hi, idx, dl):
    h, blk = lo.shape
    imax = (idx >> 4).astype(np.uint32)
    imin = (idx & 0xf).astype(np.uint32)
    val = (lo.astype(np.uint32) | hi.astype(np.uint32) << 11 |
           imax << 22 | imin << 26)
    bits = np.zeros((h, blk, 128), np.uint8)
    for p in range(30):
        bits[:, :, p] = (val >> p) & 1
    for k in range(14):
        d = dl[k]
        s = 30 + 7 * k
        for q in range(7):
            bits[:, :, s + q] = (d >> q) & 1
    return np.packbits(bits, axis=2, bitorder="little").tobytes()


def arw_blocks(raw, w, h):
    """Decode an ARW2 strip to 16 pixel values per block and keep the index."""
    lo, hi, idx, dl = to_fields(raw, w, h)
    blk = w // 16
    imax = (idx >> 4).astype(np.int64)
    imin = (idx & 15).astype(np.int64)
    rng = lo.astype(np.int32) - hi.astype(np.int32)
    sh = ((rng >= 128).astype(np.int32) + (rng >= 256) +
          (rng >= 512) + (rng >= 1024))
    v = np.empty((h, blk, 16), np.uint16)
    rows = np.arange(h)[:, None, None]
    cols = np.arange(blk)[None, :, None]
    v[rows, cols, imax[..., None]] = lo[..., None]
    v[rows, cols, imin[..., None]] = hi[..., None]
    dlt = dl.transpose(1, 2, 0)
    for i in range(16):
        k = i - (imax < i).astype(np.int64) - (imin < i).astype(np.int64)
        mask = (imax != i) & (imin != i)
        d = np.take_along_axis(dlt, np.clip(k, 0, 13)[..., None], axis=2)[..., 0]
        val = np.minimum(hi.astype(np.int32) + (d.astype(np.int32) << sh), 0x7ff)
        v[..., i] = np.where(mask, val, v[..., i])
    return v, idx


def blocks_to_planes(v):
    """Group the four Bayer block families into one 4-channel image."""
    h, blk, _ = v.shape
    re, ro = (h + 1) // 2, h // 2
    ce, co = (blk + 1) // 2, blk // 2
    p = np.zeros((re, ce * 16, 4), v.dtype)
    p[:re, :ce * 16, 0] = v[0::2, 0::2].reshape(re, -1)
    p[:re, :co * 16, 1] = v[0::2, 1::2].reshape(re, -1)
    p[:ro, :ce * 16, 2] = v[1::2, 0::2].reshape(ro, -1)
    p[:ro, :co * 16, 3] = v[1::2, 1::2].reshape(ro, -1)
    return p


def planes_to_blocks(p, h, blk):
    re, ro = (h + 1) // 2, h // 2
    ce, co = (blk + 1) // 2, blk // 2
    v = np.empty((h, blk, 16), p.dtype)
    v[0::2, 0::2] = p[:re, :ce * 16, 0].reshape(re, ce, 16)
    v[0::2, 1::2] = p[:re, :co * 16, 1].reshape(re, co, 16)
    v[1::2, 0::2] = p[:ro, :ce * 16, 2].reshape(ro, ce, 16)
    v[1::2, 1::2] = p[:ro, :co * 16, 3].reshape(ro, co, 16)
    return v


def fields_from_pixels(v, idx):
    """Rebuild ARW2 fields from decoded pixels plus block index."""
    h, blk, _ = v.shape
    imax = (idx >> 4).astype(np.int64)
    imin = (idx & 15).astype(np.int64)
    top = np.take_along_axis(v, imax[..., None], axis=2)[..., 0]
    base = np.take_along_axis(v, imin[..., None], axis=2)[..., 0]
    rng = top.astype(np.int32) - base.astype(np.int32)
    sh = ((rng >= 128).astype(np.int32) + (rng >= 256) +
          (rng >= 512) + (rng >= 1024))
    dl = np.zeros((14, h, blk), np.uint8)
    ok = imax != imin
    for i in range(16):
        mask = (imax != i) & (imin != i) & ok
        k = i - (imax < i).astype(np.int64) - (imin < i).astype(np.int64)
        rr, cc = np.nonzero(mask)
        diff = v[rr, cc, i].astype(np.int32) - base[rr, cc]
        dl[k[rr, cc], rr, cc] = np.clip(diff >> sh[rr, cc], 0, 127).astype(np.uint8)
    return top.astype(np.uint16), base.astype(np.uint16), idx, dl


def predict_idx(v):
    """Guess imax as the last maximum and imin as the first minimum."""
    mx = v.max(axis=2)
    mn = v.min(axis=2)
    imax = 15 - np.argmax(v[..., ::-1] == mx[..., None], axis=2)
    imin = np.argmax(v == mn[..., None], axis=2)
    return ((imax << 4) | imin).astype(np.uint8)


def put_blob(out, blob):
    out += struct.pack("<I", len(blob)) + blob


def get_blob(payload, pos):
    (n,) = struct.unpack_from("<I", payload, pos)
    pos += 4
    return payload[pos:pos + n], pos + n


def arw_side(d, off, length, w, h):
    """Decode a strip and return pixel blocks plus the sparse rebuild data."""
    raw = d[off:off + length]
    v, idx = arw_blocks(raw, w, h)
    pred = predict_idx(v)
    rr, cc = np.nonzero(pred != idx)
    pos = (rr * (w // 16) + cc).astype(np.uint32).tobytes()
    corr = idx[rr, cc].tobytes()
    idx = pred.copy()
    idx[rr, cc] = np.frombuffer(corr, np.uint8)
    lo, hi, idx, dl = fields_from_pixels(v, idx)
    raw2 = from_fields(lo, hi, idx, dl)
    b = np.frombuffer(raw, np.uint8).reshape(h, -1, 16)
    bad = (np.frombuffer(raw2, np.uint8).reshape(h, -1, 16) != b).any(axis=2)
    er, ec = np.nonzero(bad)
    epos = (er * (w // 16) + ec).astype(np.uint32).tobytes()
    ebytes = b[bad].tobytes()
    meta = d[:off] + d[off + length:]
    return v, (meta, pos, corr, epos, ebytes)


def file_from_pixels(planes, side, f):
    meta, posb, corr, eposb, ebytes = side
    w, h = f["w"], f["h"]
    blk = w // 16
    v = planes_to_blocks(planes, h, blk)
    idx = predict_idx(v)
    if posb:
        p = np.frombuffer(posb, np.uint32)
        c = np.frombuffer(corr, np.uint8)
        if len(p) != len(c):
            raise ValueError("corrupt archive: bad index corrections")
        idx.reshape(-1)[p] = c
    lo, hi, idx, dl = fields_from_pixels(v, idx)
    raw = np.frombuffer(from_fields(lo, hi, idx, dl), np.uint8)
    raw = raw.reshape(h, blk, 16).copy()
    if eposb:
        ep = np.frombuffer(eposb, np.uint32)
        eb = np.frombuffer(ebytes, np.uint8).reshape(-1, 16)
        if len(ep) != len(eb):
            raise ValueError("corrupt archive: bad block exceptions")
        raw.reshape(-1, 16)[ep] = eb
    return meta[:f["off"]] + raw.tobytes() + meta[f["off"]:]


def pixel_layers(files):
    """Common prefix for the pixel codecs: side data plus decoded planes."""
    out, info, frames = bytearray(), [], []
    for name, d in files:
        p = arw_parts(d)
        if not p:
            out += b"\x00"
            put_blob(out, d)
            info.append({})
            continue
        off, length, w, h = p
        v, side = arw_side(d, off, length, w, h)
        out += b"\x01"
        for blob in side:
            put_blob(out, blob)
        frames.append(blocks_to_planes(v))
        info.append({"w": w, "h": h, "off": off, "length": length})
    return out, info, frames


def read_layers(payload, info):
    """Read the common prefix; returns one entry per file and the next offset."""
    entries, pos = [], 0
    for f in info["files"]:
        typ = payload[pos]
        pos += 1
        if typ == 0:
            d, pos = get_blob(payload, pos)
            entries.append(d)
        elif typ == 1:
            side = []
            for _ in range(5):
                b, pos = get_blob(payload, pos)
                side.append(b)
            entries.append(side)
        else:
            raise ValueError("corrupt archive: bad file type")
    return entries, pos


def planes_mosaic(p):
    """Lay the four Bayer planes out as one 2D image (top/first-row order)."""
    re, wq, _ = p.shape
    m = np.empty((2 * re, 2 * wq), p.dtype)
    m[:re, :wq] = p[..., 0]
    m[:re, wq:] = p[..., 1]
    m[re:, :wq] = p[..., 2]
    m[re:, wq:] = p[..., 3]
    return m


def mosaic_planes(m, h, blk):
    re, wq = (h + 1) // 2, ((blk + 1) // 2) * 16
    p = np.empty((re, wq, 4), m.dtype)
    p[..., 0] = m[:re, :wq]
    p[..., 1] = m[:re, wq:2 * wq]
    p[..., 2] = m[re:2 * re, :wq]
    p[..., 3] = m[re:2 * re, wq:2 * wq]
    return p
