# Apollo 13 sample: offline production setup

This walkthrough prepares a Windows workstation to generate local narration and render a vertical MP4. It uses the existing Piper adapter and FFmpeg renderer; it does not call Gemini, ElevenLabs, or any cloud API.

## 1. What you need

- Python 3.10 or newer
- FFmpeg and FFprobe available on PATH
- A local Piper executable compatible with the command-line flags used by this repository: `--model`, `--output_file`, and `--length_scale`
- An English Piper ONNX voice model and its matching `.onnx.json` configuration file
- The approved narration in [examples/apollo13_short/approved_script.md](../examples/apollo13_short/approved_script.md)

Piper is offline once the executable and voice files are installed. The engine and voice model have separate licensing terms; review the selected voice's model card before commercial use. A local TTS engine does not make every voice model commercially unrestricted.

## 2. Install and verify FFmpeg

Install a Windows FFmpeg build and add its `bin` directory to PATH. Open a new PowerShell window and run:

```powershell
ffmpeg -version
ffprobe -version
```

Both commands must work. The actual render and caption-burn steps require an FFmpeg build with the subtitles/libass filter.

## 3. Install Piper and a voice

Install or download a Piper CLI build for Windows. Check its help output:

```powershell
piper --help
```

The executable must accept the three flags listed above. The current repository adapter invokes those exact flags; a different Piper CLI interface may need an adapter update before it can be used.

Download one English voice model and keep its two matching files together, for example:

- `en_US-lessac-medium.onnx`
- `en_US-lessac-medium.onnx.json`

Use the official Piper voice catalogue/repository and inspect that voice's `MODEL_CARD` or licence before choosing it. Do not rename a model without also keeping its matching config filename.

## 4. Configure the project in PowerShell

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Set the local provider and model path (change the path to where you stored your model):

```powershell
$env:VOICE_PROVIDER = "piper"
$env:PIPER_MODEL_PATH = "C:\\KICKTALE\\voices\\en_US-lessac-medium.onnx"
$env:PIPER_EXECUTABLE = "piper"
```

These are session environment variables. They do not modify the repository and should not be committed.

## 5. Run the offline setup check

From the repository root:

```powershell
.\scripts\check_offline_media_setup.ps1 -SmokeTest
```

The smoke test checks FFmpeg, FFprobe, Piper, the model and its sidecar config, then synthesizes a short local WAV and verifies that FFprobe can read it. No cloud API is called.

## 6. Production gates for this sample

The approved narration is ready as an editorial input, but it is not yet a complete production job. The existing pipeline still requires:

1. A fact-checked research dossier and claim references for factual narration.
2. A selected candidate and a validated visual plan. The Apollo 13 sample plan can be validated offline with `python -m unittest discover -s tests -p "test_apollo13_multishot_fixture.py"`.
3. Generate or supply all ten planned shot assets from `examples/apollo13_short/multishot_visual_plan.json`.
4. Human review of each asset's provenance, rights basis and exact SHA-256.
5. Piper voiceover generation, followed by listening review for pronunciation, pacing and audio quality.
6. FFmpeg multi-shot render with the SRT caption sidecar, followed by technical QC. Burned-in captions and music/SFX are not supported by this multi-shot path yet.
7. A complete human watch-through and listen before final release approval.

The multi-shot renderer supports ordered image/video shots within each scene. The Apollo 13 fixture uses ten planned AI-generated stills; no images have been generated yet. Do not use unlicensed Apollo mission photographs or imply that AI reconstructions are authentic archival footage. Clearly label illustrative recreations where needed.

## 7. Output locations

The existing pipeline writes generated files beneath its configured artifact directories. For a local sample, keep outputs under an untracked `artifacts/` folder. Do not commit voice models, generated WAVs, large images, or rendered MP4s to Git.

## Important limitation

This setup guide does not claim that a complete Apollo 13 video has been rendered. It prepares and verifies the local media tools. Script approval alone does not bypass research, asset approval, voice listening review, technical QC or final human approval.
