# sanbao-video-gen documentation alignment

Goal: implement the seven Seedance and MiniMax pages opened from the documentation
navigation on 2026-11-27. Preserve existing local credentials and paid submission boundaries.

Architecture: retain the Node standard-library CLI and injectable runtime.
Keep model capabilities and validation in model-specs.mjs; asset request validation
in asset-requests.mjs; task lifecycle and downloads in video.mjs.

- [x] Add offline tests for all six model IDs, resolution and duration boundaries,
  frame/reference exclusions, tail-only H3, asset IDs and reference video limits.
- [x] Implement model rules and offline dry-run without credential or usage reads.
- [x] Implement explicit/saved provider routing, persistent task results, deletion,
  and all ten Seedance asset/group actions using the documented response envelope.
- [x] Test submission once, recovery after network/download errors, task routing,
  deletion guards, request bodies, redaction and safe downloads with fake boundaries.
- [x] Add a public runtime template and ignore real config, credentials and outputs.
  Keep the existing runtime config untouched and usable.
- [x] Set display name to sanbao-video-gen(视频生成). Rewrite SKILL.md as agent execution
  instructions and README.md as user introduction, setup and usage instructions.
  Link maintained parameter references to the seven official pages.
- [x] Run Node tests, CLI help/model/dry-run checks, skill validation and an audit
  of shareable files. Do not submit paid generation or mutate remote assets.

Verification: `node --test scripts/test-*.mjs`, `node --check scripts/video.mjs`,
and the local skill-creator validator. No repository exists here, so no commit,
push or repository creation is part of this task.

Result: 28 offline tests passed. CLI syntax, skill metadata, four documents'
local links, and real local PNG decoding/Base64 dry-runs passed. Upload audit
excluded runtime.json and found 15 shareable files with no matching credential
patterns. The original runtime.json timestamp remained unchanged. No paid video
requests or remote asset operations were performed.
