---
name: sanbao-music-download
description: "Use to download requested songs or QQ/NetEase playlists with musicdl and prepare local or OneMusic imports. Not for local-library recommendations or unsolicited cookie extraction."
metadata:
  author: sanbao
  tags: [music, downloads, playlists]
---

# sanbao-music-download

Download personal playlists / search hits with **musicdl**, then prepare an
**import-ready** folder (audio + same-name `.lrc`) for local players.

**Language:** match the user. Prefer Chinese when the user writes Chinese.

## 脚本入口

脚本路径相对本技能目录；从其他工作区调用时使用绝对路径，具体参数遵循下文流程。

| 脚本 | 用途 |
| --- | --- |
| `scripts/download_playlist.py` | 下载指定 QQ 或网易云歌单并记录结果 |
| `scripts/download_songs.py` | 按用户歌名清单精确检索和下载 |
| `scripts/compress_for_import.py` | 仅在明确要求时制作 OneMusic 导入副本 |
| `scripts/extract_cookies.py` | 仅在明确授权时读取指定平台登录信息 |

## Hard rules

1. **Personal / educational use only.** Do not help mass redistribution or
   commercial piracy. Remind the user to respect copyright and platform ToS.
2. **Never print, commit, or paste full Cookie values** into chat, git, or logs.
   Store cookies only in a local file with mode `600` (e.g. `qq-cookies.txt`).
3. **Preserve original format and quality by default.** Do not re-encode, compact,
   or discard FLAC unless the user asks. Lyrics are optional.
4. Prefer writing files under a clear library root, e.g.
   `$MUSIC_LIBRARY` or `~/Music/musicdl-library/` or a path the user chooses.
5. After work, always give the user the **absolute path** of the folder to import.

## OneMusic import contract (verified)

OneMusic accepts:

| Item | Detail |
|------|--------|
| Audio | `mp3`, `m4a`, `flac`, `wav`, `aac`, `aiff`, `alac`, `caf` — **not** `ogg` (convert first) |
| Import | Folder (recursive) or ZIP via **Import Music** |
| Lyrics | Sidecar **`same-basename.lrc`** next to the audio (preferred), or embedded lyrics tags |
| Dedupe | Content hash — re-importing the same files is safe |

Workflow for the user:

1. Open OneMusic (Mac/iOS).
2. **Import Music** → select the prepared folder.
3. Play a track → open lyrics panel to verify `.lrc` sync.

## Setup (first run)

On Windows use the skill-local interpreter directly:

```powershell
python -m venv --system-site-packages "<skill>/.venv"
& "<skill>/.venv/Scripts/python.exe" -m pip install "musicdl==2.14.2"
& "<skill>/.venv/Scripts/python.exe" "<skill>/scripts/download_songs.py" --list "songs.txt" --out "F:/media/music"
```

For title lists, use the verified batch workflow below. Keep authentication
optional; do not extract browser cookies automatically. Subscription-only,
DRM-protected, or preview-only tracks remain unresolved without an authorized
download path. The verified batch adapter uses official, unencrypted platform
responses and disables the library's third-party parsing services.

Skill scripts live in `${SKILL_DIR}/scripts` (directory containing this `SKILL.md`
plus `scripts/`).

```bash
SKILL_DIR="$(cd "$(dirname "$0")/.." 2>/dev/null; pwd)"  # when inside scripts/
# From agent: resolve path of this skill's SKILL.md parent as SKILL_DIR

bash "${SKILL_DIR}/scripts/setup.sh"
# creates ${SKILL_DIR}/.venv and installs musicdl only
# Optional cookie helper, only when requested:
# bash "${SKILL_DIR}/scripts/setup.sh" --with-cookies
```

Requirements:

- Python 3.11+ (`download_songs.py` uses `hashlib.file_digest`)
- `ffmpeg` and `ffprobe` on PATH (full-track validation, fingerprints and optional conversion)
- Network access to music platforms

Optional env:

```bash
export MUSIC_LIBRARY="$HOME/Music/musicdl-library"
```

## Default quality policy

| Goal | What to do |
|------|------------|
| **Default (recommended)** | Keep downloaded audio unchanged, including FLAC and OGG |
| User wants smaller copies | Run `compress_for_import.py --bitrate 128k` into a separate folder |
| User wants better source quality | Keep the platform's original file; increasing re-encode bitrate cannot recover source quality |
| User wants lossless / VIP | Keep FLAC; **optionally** extract cookies (below) |

Cookie / login is **optional**, not required for basic downloads. Only use when:

- Many tracks fail without login, or
- User explicitly wants higher platform quality

## Workflow A — QQ / NetEase playlist (primary)

User provides a share URL, e.g.

`https://y.qq.com/n/ryqq_v2/playlist/4211293243`

```bash
source "${SKILL_DIR}/.venv/bin/activate"
python "${SKILL_DIR}/scripts/download_playlist.py" "PLAYLIST_URL" \
  --out "${MUSIC_LIBRARY:-$HOME/Music/musicdl-library}/from-playlists"
```

Only if the user requests compact OneMusic import:

```bash
python "${SKILL_DIR}/scripts/compress_for_import.py" \
  --src "${MUSIC_LIBRARY:-$HOME/Music/musicdl-library}/from-playlists" \
  --out "${MUSIC_LIBRARY:-$HOME/Music/musicdl-library}/import-ready" \
  --bitrate 192k
```

Tell the user to import the **absolute** `--out` path (or the subfolder named after the playlist).

## Workflow B — keyword / popular songs batch

The local `download_songs.py` is adapted for exact title lists:

- Compare normalized full titles, not substrings or search-result position.
  Ignore performer differences unless requested; do not treat `Fade` as `Faded`
  or `起风` as `起风了`. Benign punctuation and explicit version annotations may differ.
- Check existing files using full title candidates; never skip on a short prefix.
- Download into staging, compare measured duration against the source's
  full-track duration, and decode the entire audio before counting success.
  Missing authoritative duration or a trial-only download is unresolved.
- Preserve downloaded bytes; check SHA256 of file and compressed audio stream
  before adding it to the target library. Do not delete existing library files.
- Persist per-title success, existing-file, duplicate, and failure details
  with actual paths and sources. Continue through individual failures.

`--workers` controls concurrent titles (default 3, maximum 4); `--work` selects
the staging/report directory and `--source-timeout` bounds each platform attempt.
The final report is `歌曲补齐报告.json` in the output folder. Preserve the actual
performer and version in filenames and reporting even when performer is unrestricted.

```bash
# songs.txt: one exact song title per line; # comments allowed
python "${SKILL_DIR}/scripts/download_songs.py" \
  --list "${SKILL_DIR}/references/songs.example.txt" \
  --out "${MUSIC_LIBRARY:-$HOME/Music/musicdl-library}/popular" \
  --limit 40

# Do not run compress_for_import.py unless explicitly requested.
```

## Optional cookies (higher quality / harder playlists)

Only when needed:

Install the optional helper using the same skill interpreter:
`"<skill>/.venv/Scripts/python.exe" -m pip install browser-cookie3` on Windows,
or `bash "<skill>/scripts/setup.sh" --with-cookies` on macOS/Linux.
This installs support only; it does not read browser cookies.

```bash
# macOS Chrome logged into y.qq.com — may prompt Keychain access
python "${SKILL_DIR}/scripts/extract_cookies.py" --domain qq.com \
  --out "${MUSIC_LIBRARY:-$HOME/Music/musicdl-library}/qq-cookies.txt"
```

`download_playlist.py` auto-loads `qq-cookies.txt` next to the out dir or
`MUSIC_LIBRARY` if present. When the user declines cookie use, pass
`--no-cookies` to prevent discovering or reading those files. **Do not** echo cookie contents.

Manual fallback: user pastes Cookie header from DevTools into that file themselves.

## Interactive search (musicdl CLI)

```bash
source "${SKILL_DIR}/.venv/bin/activate"
musicdl -k "晴天 周杰伦" -m NeteaseMusicClient,QQMusicClient,MiguMusicClient
```

## Post-download checklist

- [ ] Count audio vs `.lrc` (lyrics optional but preferred)
- [ ] Verify full title, source duration, complete decoding, and content dedupe
- [ ] Preserve original bytes and formats unless conversion was requested
- [ ] Report absolute import path + size
- [ ] Give successful and unresolved counts with a report path

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `No module named musicdl` | Install with the selected skill interpreter; use `setup.sh` only on macOS/Linux |
| Playlist empty | Check share link; try cookies; ensure playlist is public/shareable |
| Only VIP tracks fail | Optional cookies + user subscription; or search alternate source |
| OneMusic no lyrics | Ensure `song.mp3` + `song.lrc` same basename |
| Files huge (~FLAC) | Preserve originals; run `compress_for_import.py` only when smaller copies were requested |
| Keychain denied for cookies | User allows Chrome cookie access, or paste Cookie manually |

## Request Examples

- “把 songs.txt 里这些歌补到我的音乐目录”：读取精确歌名列表，先查现有文件；逐曲完整校验并给出成功、重复和未解决清单，保留原格式。
- “下载这个公开歌单，不要读取浏览器 Cookie”：使用歌单路线、现有环境及 `--no-cookies`；遵从免 Cookie 限制，无法取得完整音频的项目如实保留为未解决。
- “继续刚才失败的三首”：从原报告提取未解决项，保留已完成文件，不重新下载整批。
- “把现有 FLAC 做成小体积导入副本”：仅在新目录转换副本，保留原文件；这不授权重新下载或读取登录信息。
- 只问歌曲推荐时回答推荐，不启动下载；只问安装和用法时不访问音乐平台或浏览器凭据。

## References

- `references/onemusic-import.md` — OneMusic details
- `references/songs.example.txt` — sample keyword list
- Upstream: https://github.com/CharlesPikachu/musicdl
