# Local and Cloud Voiceover Production

The voiceover stage creates one WAV master per approved script scene. It does not rewrite narration, mix music, create captions, or render a video.

## Provider selection

Set `VOICE_PROVIDER` to exactly one of:

- `elevenlabs`: cloud TTS, configured with `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID`. See [ElevenLabs Voiceover Provider](ELEVENLABS_VOICEOVER_PROVIDER.md).
- `piper`: offline local TTS, configured with `PIPER_MODEL_PATH` and an installed Piper executable.

The provider factory does not silently fall back. Select the provider explicitly so a quota error cannot unexpectedly change the voice used in a video.

## Free local engine: Piper

Piper is an offline text-to-speech engine. This integration calls a locally installed Piper CLI and a local ONNX voice model; it makes no cloud API calls and needs no API key. The executable and voice model must be installed separately. Check the license and usage terms of the selected voice model before commercial use; an open-source engine does not automatically make every voice model unrestricted.

Configure environment variables:

- `PIPER_MODEL_PATH`: absolute path to the selected .onnx voice model.
- `PIPER_EXECUTABLE`: optional executable path/name; defaults to `piper`.
- `PIPER_TIMEOUT_SECONDS`: optional per-scene timeout; defaults to 180.

Example PowerShell:

```powershell
$env:VOICE_PROVIDER = "piper"
$env:PIPER_MODEL_PATH = "C:\\tts\\voices\\en_US-example-medium.onnx"
$env:PIPER_EXECUTABLE = "piper"
```

## Usage

```python
from production_orchestrator.providers.tts_factory import create_tts_provider_from_env
from production_orchestrator.pipeline import EarlyPipelineRunner

tts = create_tts_provider_from_env()
runner = EarlyPipelineRunner(orchestrator, runtime, voiceover_provider=tts)
result = runner.run_voiceover(job_id, output_dir="artifacts/voiceover")
```

The agent writes scene-level WAV files plus `voiceover_manifest.json`. The manifest records the exact approved-script SHA-256, scene narration, audio paths, measured duration, sample rate, channels, provider, and voice profile. Any script edit changes the fingerprint and requires human re-approval before voiceover is regenerated.

## QA boundary

Automated checks confirm that each scene produced a readable, non-empty WAV file. They cannot reliably judge pronunciation, emotional tone, pacing, clipping, or artifacts. A human must listen to the complete narration before the video-editing stage.
