"""Lossless x264 codec for ARW2 pixels plus the packed 11th bit."""
import os
import struct
import tempfile

import numpy as np

from utils.arw2 import file_from_pixels, mosaic_planes, pixel_layers, planes_mosaic, read_layers
from utils.ffmpeg_util import ffmpeg_run

TMP = tempfile.gettempdir()

def reorder_positions(frames:list) -> list[int]:
    """Алгоритм Хелда — Карпа.
    Решает задачу коммивояжёра, находя кратчайший незамкнутый путь через все вершины"""
    n=len(frames)
    # shortcut: int16 assumes ARW2 11-bit samples (|a-b| < 2^15); use int32 for wider input
    f=[x.astype(np.int16) for x in frames]
    D=np.zeros((n,n),np.int64)
    for i in range(n):
        for j in range(i+1,n):
            D[i,j]=D[j,i]=int(np.abs(f[i]-f[j]).sum(dtype=np.uint64))
    FULL=1<<n
    INF=10**18
    dp=[[INF]*n for _ in range(FULL)]
    par=[[-1]*n for _ in range(FULL)]
    for i in range(n):
        dp[1<<i][i]=0
    for mask in range(FULL):
        for last in range(n):
            c=dp[mask][last]
            if c>=INF or not(mask&(1<<last)):
                continue
            for nxt in range(n):
                if mask&(1<<nxt):
                    continue
                nm=mask|(1<<nxt)
                nc=c+int(D[last,nxt])
                if nc<dp[nm][nxt]:
                    dp[nm][nxt]=nc
                    par[nm][nxt]=last
    mask=FULL-1
    end=min(range(n),key=lambda i:dp[mask][i])
    opt=[]
    cur,m=end,mask
    while cur!=-1:
        opt.append(cur)
        p=par[m][cur]
        m^=1<<cur
        cur=p
    opt.reverse()
    return opt


def video_comp(files, ffmpeg):
    if not files:
        raise SystemExit('no files provided')
    out, info, frames = pixel_layers(files)
    mos = [planes_mosaic(p) for p in frames]
    order = reorder_positions(mos)
    enc_mos = [mos[i] for i in order]
    enc = low = b""
    if enc_mos:
        h, w = enc_mos[0].shape
        if any(m.shape != (h, w) for m in enc_mos):
            raise SystemExit("arw_video codec needs equal ARW dimensions")
        # video holds 10 bits per sample; the 11th bit goes to a packed stream.
        raw = b"".join((m >> 1).astype("<u2").tobytes() for m in enc_mos)
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            dst = os.path.join(tmp, "v.mkv")
            # X264 -preset veryslow is pretty effective too
            ffmpeg_run(ffmpeg, [
                "-f", "rawvideo", "-pix_fmt", "gray10le",
                "-s", f"{w}x{h}", "-framerate", "1", "-i", "pipe:0",
                "-c:v", "libaom-av1", "-cpu-used", "0", "-crf", "0",
                "-g", "999999", "-lossless", "1", "-aom-params", "arnr-maxframes=15",
                "-pix_fmt", "gray10le", dst
            ], raw)
            enc = open(dst, "rb").read()
            # TODO: compress low(broetli?)
        low = b"".join(np.packbits((m & 1).astype(np.uint8).reshape(-1)).tobytes()
                       for m in enc_mos)
    out += struct.pack("<I", len(enc)) + enc
    out += struct.pack("<I", len(low)) + low
    return bytes(out), {"files": info, "w": enc_mos[0].shape[1] if enc_mos else 0,
                        "h": enc_mos[0].shape[0] if enc_mos else 0,
                        "order": order}


def video_decomp(payload, info, sizes, ffmpeg):
    entries, pos = read_layers(payload, info)
    (n,) = struct.unpack_from("<I", payload, pos)
    pos += 4
    enc = payload[pos:pos + n]
    pos += n
    (n,) = struct.unpack_from("<I", payload, pos)
    pos += 4
    low = payload[pos:pos + n]
    pos += n
    if pos != len(payload):
        raise ValueError("corrupt archive: trailing data")
    nframes = sum(isinstance(e, list) for e in entries)
    mosaics = ()
    if nframes:
        h, w = info["h"], info["w"]
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            src = os.path.join(tmp, "v.mkv")
            open(src, "wb").write(enc)
            raw = ffmpeg_run(ffmpeg, ["-i", src, "-f", "rawvideo",
                                      "-pix_fmt", "gray10le", "pipe:1"])
        if len(raw) != nframes * h * w * 2:
            raise ValueError("corrupt archive: bad video size")
        hi = np.frombuffer(raw, "<u2").reshape(nframes, h, w)
        bits = np.unpackbits(np.frombuffer(low, np.uint8))[:nframes * h * w]
        mosaics = (hi << 1) | bits.reshape(nframes, h, w)
        order = info.get("order", list(range(nframes)))
        inv = [0] * nframes
        for enc_i, orig_i in enumerate(order):
            inv[orig_i] = enc_i
        mosaics = [mosaics[i] for i in inv]
    it = iter(mosaics)
    out = []
    for e, f, size in zip(entries, info["files"], sizes):
        if isinstance(e, list):
            d = file_from_pixels(mosaic_planes(next(it), f["h"], f["w"] // 16),
                                 e, f)
        else:
            d = e
        if len(d) != size:
            raise ValueError("corrupt archive: bad file size")
        out.append(d)
    return out
