# AGENTS.md

## What this is

Small lossless archiver for flat folders of Sony ARW2 files. `rawarch.py` is the
CLI and container entry point; the codec and pixel logic live in separate
modules. There is no test suite or CI; lint is `uv run ruff check .`.

Three codecs only:

- `jpegxl` (default): ARW2 -> real 11-bit pixels -> four Bayer planes -> one
  4-channel image **per ARW** -> lossless JPEG-XL. No external executable.
- `image_batch`: same pixels, but all ARW frames stacked into one big 4-channel
  image -> one lossless JPEG-XL. No external executable.
- `video`: same pixels -> 2D mosaic -> lossless x264 `gray10le` 10-bit video +
  packed 11th bit. Needs ffmpeg with 10-bit `libx264`.

Container `.arwtar`: `b"ARWTAR01"` | 4-byte little-endian JSON-header length |
JSON header | codec payload. The `codec` string in the header must match the CLI.

LZMA, `fields`, `gif`, and the old PNG codec (then called `images`) were
deliberately removed.
Do not restore them without being asked; their numbers are history in
`results.md`.

## Commands

```bash
uv sync
uv run rawarch.py --comp raws raws.arwtar                    # jpegxl, default
uv run rawarch.py --decomp raws.arwtar out

uv run rawarch.py --comp raws raws.batch.arwtar --codec image_batch
uv run rawarch.py --decomp raws.batch.arwtar out

uv run rawarch.py --comp raws raws.video.arwtar --codec video --ffmpeg PATH
uv run rawarch.py --decomp raws.video.arwtar out --ffmpeg PATH

uv run ruff check .
```

`ffmpeg` is not on PATH on this machine. Pass `--ffmpeg` or set `FFMPEG`; a
known-working binary is
`C:\Users\laptop\AppData\Local\JDownloader 2.0\tools\Windows\ffmpeg\x64\ffmpeg.exe`.

Full-set runs are expensive: both JPEG-XL codecs take about 2 min to compress
and 1 min to decompress; `video` about 1.5 min each way. Prefer a one-file smoke
test while iterating.

## Verification

Lossless means every decompressed file must match the source byte-for-byte.
After any codec or container change, run a full-set compress + decompress and
compare SHA-256 for all files in `raws/`; do not judge by archive size alone.
Update `results.md` with the new size, time, and exact-check result.

## Code map

- `rawarch.py`: CLI, folder I/O, archive header and codec dispatch.
- `arw2.py`: TIFF/SubIFD parsing (`arw_parts`), ARW2 block decode (`arw_blocks`),
  Bayer plane conversion (`blocks_to_planes` / `planes_to_blocks`), sparse side
  data, and the video mosaic helpers.
- `codecs_jpegxl.py`: per-ARW JPEG-XL codec (`jpegxl_comp` / `jpegxl_decomp`).
- `codecs_image_batch.py`: stacked JPEG-XL codec (`image_batch_comp` /
  `image_batch_decomp`).
- `codecs_video.py`: x264 stream plus packed low bit (`video_comp` /
  `video_decomp`).
- `ffmpeg_util.py`: ffmpeg discovery and invocation.

## Gotchas

- Input assumptions: Sony ARW2 (`W % 16 == 0`, strip length `W*H`). Non-ARW
  files fall back to a raw length-prefixed blob. `image_batch` and `video` also
  need all frames to have equal dimensions; `jpegxl` does not.
- Old archives with `codec: "images"` are readable as `jpegxl`; new archives
  never write that name.
- Side information is stored uncompressed by design; final compression is meant
  to be done externally with 7-Zip on the `.arwtar`.
- `raws.tar.paq8px217` is modified by an external paq8px process; do not touch
  it. Do not use `paq8px.exe`.
- `raws/` is source data. Do not edit it in place.
- `raws.arwtar` is a generated benchmark artifact and is currently untracked;
  large `raws.*` files in the root are baselines, not build outputs.
- Runtime is Python >=3.14 through `uv`; dependencies are only `numpy` and
  `imagecodecs`. Pillow was removed with the GIF codec.
