# OneMusic import

## Supported audio

`aac`, `aif`, `aiff`, `alac`, `caf`, `flac`, `m4a`, `mp3`, `wav`

**Not supported:** `ogg` / `opus` — convert with ffmpeg first.

## Lyrics

1. **Sidecar LRC (best):** `Track Name.mp3` + `Track Name.lrc`
2. Embedded unsynced lyrics in tags (fallback)

LRC lines look like:

```text
[00:12.34]第一句歌词
[00:15.00]第二句歌词
```

## UI

- macOS: toolbar **Import Music** or File → Import Music…
- Accepts multiple audio files, a **folder**, or a **ZIP**
- Files are **copied** into app support (`…/OneMusic/Media/`), originals stay put
- Duplicate content hashes are skipped

## Recommended folder layout for import

```text
import-ready/我喜欢/
  晴天 - xxx.mp3
  晴天 - xxx.lrc
  稻香 - yyy.mp3
  稻香 - yyy.lrc
```

Flat folder is easiest. Nested folders also work (recursive scan).
