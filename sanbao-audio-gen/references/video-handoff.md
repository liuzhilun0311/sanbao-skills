# Video handoff

Official integration references:

- Remotion Audio: https://www.remotion.dev/docs/audio
- Remotion staticFile: https://www.remotion.dev/docs/staticfile
- Hyperframes: https://github.com/heygen-com/hyperframes

`synthesize` normally exports audio and metadata. Add `--handoff remotion`,
`--handoff hyperframes`, or `--handoff all` only for the requested video framework:


- `audio.wav`: joined narration, including requested pauses.
- `clips/<scene-id>.wav`: one independently usable clip per scene.
- `manifest.json`: relative asset paths, real seconds, frame positions, original
  text, chosen voice/model/settings, and SHA-256 hashes; never credentials.
- Optional `remotion.tsx`: a reusable `Voiceover` component and composition duration.
- Optional `hyperframes.html`: a timeline fragment with an audio track.
- `checkpoint.json`: resumable completed-scene metadata, without credentials.

For these framework integrations, choose an output directory inside the video's `public` directory when appropriate,
for example `<project>/public/voiceover`, with `--public-prefix voiceover`.
Otherwise copy the complete generated output directory there and preserve relative
paths. The prefix is a public asset path, not a filesystem path. Generated snippets
assume that path; merely writing a snippet does not install it into an existing
video project.

The Remotion fragment plays the joined master once, so per-scene frame rounding
does not introduce accumulated audio gaps. Set the composition's `fps` and
`durationInFrames` to the exported values. Use manifest scene start/end seconds
or start/end frames for visual scheduling. An `endFrame` is exclusive.
Individual rounded scene frame ranges can overlap by one frame at a boundary;
the exact seconds remain authoritative.

The Hyperframes fragment uses its documented `audio` element and `data-start`,
`data-duration`, and `data-track-index`. Insert it into the composition DOM and
ensure the enclosing composition lasts at least the manifest duration. No browser
autoplay or signed provider URL is required for the exported local assets.

Scene `durationSeconds` covers speech only; `pauseAfterSeconds` is separate.
The next scene starts after speech plus its pause. `durationInFrames` for the
whole video is `ceil(actual_total_seconds * fps)`.

When native subtitle parameters are enabled and the provider returns word timing,
`manifest.words` contains actual provider times, shifted by measured preceding
audio and local pauses. `wordAlignment` is true only when words are present.
No estimated words or fabricated SRT are produced. Scene spans alone are not
word alignment. Original encoded provider audio, when requested through native
parameters, is retained under `clips/*-provider-*`; normalized WAV exports do not
guarantee preservation of AIGC container metadata.

Resume verifies the normalized clip hash and the presence and safe relative
paths of retained provider files. New checkpoints also store their SHA-256
hashes; older checkpoints without those hashes can only verify file presence.
Missing or changed provider files stop resume without another paid request.
Restore the original files before continuing; an explicit new generation may
incur another charge.
