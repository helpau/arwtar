# rawarch

Lossless(-30%) archiver for folders of Sony ARW2 files (and JPG helpers).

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
