# Unified local configuration

Path: `$XDG_CONFIG_HOME/sanbao-audio-gen/config.json` (default
`~/.config/sanbao-audio-gen/config.json`), or `%APPDATA%/sanbao-audio-gen/config.json`
on Windows. `VOICE_BRIDGE_CONFIG` overrides the file path.
The file is created by the first successful `configure` command.

Use this PowerShell variable for the commands below:

```powershell
$script = "<skill-directory>/scripts/voice_bridge.py"
```

## First-time credentials

Run interactively; input is hidden. Doubao defaults to 3.0:

```powershell
python $script configure doubao --save-key
python $script configure bailian --save-key
```

Bailian prompts for its workspace ID first when missing. API keys are saved
as current-user DPAPI ciphertext in `key_dpapi`. Environment variables take
precedence: `DOUBAO_TTS_API_KEY` and `DASHSCOPE_API_KEY`, or the configured
`key_env`. The script prints neither plaintext keys nor their ciphertext.

## Editable fields

Saved provider settings cover voice, model, region, workspace and credential
lookup. The CLI does not currently save speed or emotion defaults: synthesis
uses speed `1.0` and empty expression instructions unless supplied per request.
The web library's `preferences.json` restores its last form independently; it
does not change synthesis defaults.

Ordinary non-secret configuration looks like this; the generated file may also
contain `key_dpapi`. Preserve that field when changing ordinary preferences.
Do not paste a plaintext API key into this example.

```json
{
  "doubao": {
    "model": "doubao-seed-tts-3.0",
    "voice": "multi_female_tuanzi_v3_uranus_bigtts",
    "key_env": "DOUBAO_TTS_API_KEY"
  },
  "bailian": {
    "model": "qwen-audio-3.1-tts-flash",
    "voice": "longanhuan_v3.1",
    "region": "china",
    "workspace": "<your-workspace-id>",
    "key_env": "DASHSCOPE_API_KEY"
  }
}
```

The workspace placeholder is illustrative, not valid configuration.
API endpoints and authentication headers are selected by the adapter rather
than typed into this file.

## Doubao model choice

Both generations use the configured Doubao key, subject to that key's permissions.
For a single generation request:

```powershell
python $script synthesize --provider doubao --model 2.0 --text-file <text.txt> --output <output-directory>
python $script synthesize --provider doubao --model 3.0 --text-file <text.txt> --output <other-output-directory>
```

Each command may add `--voice`, `--speed` and `--emotion`.
Model selection here does not change saved preferences or credentials.

To persist a different default model instead:

```powershell
python $script configure doubao --model 2.0
python $script configure doubao --model 3.0
```

These are alternatives. Run only the one matching the desired default.
Switching models through `configure` selects the generation's default voice
and retains the saved key. Supply `--voice` for another compatible voice.
When editing the JSON manually, update both `model` and `voice` together:

| Generation | Stored Model | Default Voice |
|---|---|---|
| 2.0 | `seed-tts-2.0` | `zh_female_vv_uranus_bigtts` |
| 3.0 | `doubao-seed-tts-3.0` | `multi_female_tuanzi_v3_uranus_bigtts` |

`python $script status` reports settings and credential availability.
It makes no API calls and does not prove remote model activation or key validity.
