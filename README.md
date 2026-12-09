# rawarch

Lossless(-30%) archiver for folders of Sony ARW2 files (and JPG helpers).
```
raws.tar                      226073600 bytes (215.6 MiB)
raws.7z                       196093925 bytes (187.0 MiB)
raws.tar.7z                   190683145 bytes (181.8 MiB)
raws.tar.paq8px217            158375254 bytes (151.0 MiB)
___
raws.arw_jpegxl.arwtar        152417462 bytes (145.4 MiB)
raws.arw_batch_flip.arwtar    152402295 bytes (145.3 MiB)
raws.video.arwtar.br          149391827 bytes (142.5 MiB)
```

## Run

```bash
uv sync
uv run rawarch.py --comp raws raws.arwtar --codec arw_video
uv run rawarch.py --decomp raws.arwtar out --codec arw_video
```

## Build Windows exe

`ffmpeg.exe` is shipped as separate file next to the exe and are
used on Windows when `--ffmpeg` is not passed.

```powershell
uv sync --group dev
uv run python -OO -m PyInstaller --onefile --name rawarch --console --collect-all imagecodecs rawarch.py
Copy-Item "ffmpeg\x64\ffmpeg.exe" dist\
```

Result: `dist\rawarch.exe` + `dist\ffmpeg.exe`.
