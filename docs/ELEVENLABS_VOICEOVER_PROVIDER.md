# ElevenLabs Voiceover Provider

KICKTALE supports ElevenLabs as an optional cloud TTS provider while keeping the existing local Piper adapter.

## Runtime configuration

Set these environment variables in the deployment environment (for example, Render's service Environment page):

- `VOICE_PROVIDER=elevenlabs`
- `ELEVENLABS_API_KEY`: secret API key; store it as a secret environment variable, never in source control.
- `ELEVENLABS_VOICE_ID`: the selected ElevenLabs voice ID.
- `ELEVENLABS_MODEL_ID`: optional; defaults to `eleven_multilingual_v2`.
- `ELEVENLABS_TIMEOUT_SECONDS`: optional; defaults to `120`.

Do not add real keys to `.env.example`, source files, GitHub Actions, commits, or issue comments. The application reads the key only when a scene is synthesized. Constructing the provider makes no network request.

## Usage

```python
from production_orchestrator.providers.tts_factory import create_tts_provider_from_env
from production_orchestrator.pipeline import EarlyPipelineRunner

tts = create_tts_provider_from_env()
runner = EarlyPipelineRunner(
    orchestrator,
    runtime,
    voiceover_provider=tts,
)
result = runner.run_voiceover(job_id, output_dir="artifacts/voiceover")
```

The adapter requests raw 44.1 kHz PCM from ElevenLabs and wraps it in a standard mono, 16-bit WAV file. This keeps it compatible with the existing scene-level voiceover manifest and FFmpeg editing stage. Each script scene makes one TTS request.

Optional per-job voice profile settings are `voice_id`, `stability`, `similarity_boost`, `style`, and `use_speaker_boost`. Numeric settings must be between 0 and 1. The voice ID may be overridden per job; the API key remains an environment secret.

## Fallback policy

Piper remains available by setting `VOICE_PROVIDER=piper` and configuring `PIPER_MODEL_PATH`. Provider selection is explicit: the application does not silently switch voices after an ElevenLabs error or quota limit. An operator can deliberately rerun with Piper, then listen to and approve the resulting narration.

## Cost and rights

The adapter does not assume the account has free credits or commercial-use rights. Check the current ElevenLabs plan, credit allowance, and licence for the intended publishing use before enabling live generation. Unit tests mock the HTTP response and do not use credits.
