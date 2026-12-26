import base64
import re
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse

import imageio_ffmpeg
import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from agents.voiceover_agent import (
    AudioGenerationRequest,
    DEFAULT_KICKTALE_VOICE_ID,
    ELEVENLABS_DEFAULT_MODEL,
    get_elevenlabs_api_key,
    synthesize_audio,
)

router = APIRouter()
APP_VERSION = "11.1.0"
FFMPEG_TIMEOUT_SECONDS = 240
MAX_ASSET_BYTES = 12 * 1024 * 1024
MAX_TOTAL_ASSET_BYTES = 64 * 1024 * 1024
MAX_MUSIC_BYTES = 5 * 1024 * 1024
ALLOWED_PIXABAY_HOSTS = ("pixabay.com",)


class ShortsRenderRequest(BaseModel):
    headline: str = Field(min_length=3, max_length=300)
    script: dict
    visual_plan: list[dict] = Field(default_factory=list, max_length=12)
    stock_assets: list[dict] = Field(default_factory=list, max_length=100)
    human_approved: bool = False
    assets_licence_confirmed: bool = False
    voice_id: str = Field(default=DEFAULT_KICKTALE_VOICE_ID, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    model_id: str = Field(default=ELEVENLABS_DEFAULT_MODEL, max_length=100)
    stability: float = Field(default=0.45, ge=0, le=1)
    similarity_boost: float = Field(default=0.75, ge=0, le=1)
    style: float = Field(default=0.35, ge=0, le=1)
    use_speaker_boost: bool = True
    background_music_base64: str | None = Field(default=None, max_length=7_000_000)
    music_licence_confirmed: bool = False


def extract_shorts_script(script):
    payload = script.get("scripts") if isinstance(script.get("scripts"), dict) else script
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="script must contain a shorts object.")
    shorts = payload.get("shorts") if isinstance(payload.get("shorts"), dict) else payload
    narration = shorts.get("full_narration")
    scenes = shorts.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 12:
        raise HTTPException(status_code=422, detail="The Shorts script must contain between 1 and 12 scenes.")
    if not isinstance(narration, str) or not narration.strip():
        narration = " ".join(str(scene.get("narration", "")).strip() for scene in scenes if isinstance(scene, dict)).strip()
    if len(narration) < 30:
        raise HTTPException(status_code=422, detail="The Shorts narration is missing or too short.")
    if len(narration) > 10000:
        raise HTTPException(status_code=422, detail="Shorts narration exceeds the 10,000-character ElevenLabs request limit.")
    return narration, [scene for scene in scenes if isinstance(scene, dict)]


def flatten_assets(stock_assets):
    flattened = []
    for item in stock_assets:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("assets"), list):
            scene_number = item.get("scene_number")
            for asset in item["assets"]:
                if isinstance(asset, dict):
                    flattened.append({**asset, "scene_number": asset.get("scene_number", scene_number)})
        else:
            flattened.append(item)
    return flattened


def validate_pixabay_url(url):
    if not isinstance(url, str) or len(url) > 2048:
        raise HTTPException(status_code=422, detail="Each stock asset must have a valid Pixabay asset URL.")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    allowed = any(host == root or host.endswith("." + root) for root in ALLOWED_PIXABAY_HOSTS)
    if parsed.scheme != "https" or not allowed or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Stock downloads are restricted to HTTPS Pixabay asset hosts.")
    return url


def download_pixabay_asset(url, destination, total_downloaded=0):
    current = validate_pixabay_url(url)
    session = requests.Session()
    for _ in range(4):
        try:
            response = session.get(current, stream=True, timeout=(8, 25), allow_redirects=False)
        except requests.RequestException as error:
            raise HTTPException(status_code=502, detail=f"Stock asset download failed: {type(error).__name__}.")
        if response.status_code in {301, 302, 303, 307, 308}:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise HTTPException(status_code=502, detail="Pixabay returned an invalid asset redirect.")
            current = validate_pixabay_url(urljoin(current, location))
            continue
        if response.status_code != 200:
            response.close()
            raise HTTPException(status_code=502, detail=f"Pixabay asset download failed (HTTP {response.status_code}).")
        content_type = response.headers.get("Content-Type", "").lower()
        if not (content_type.startswith("video/") or content_type.startswith("image/") or "octet-stream" in content_type):
            response.close()
            raise HTTPException(status_code=422, detail="The selected Pixabay URL did not return a video or image.")
        declared = response.headers.get("Content-Length")
        if declared:
            try:
                too_large = int(declared) > MAX_ASSET_BYTES
            except ValueError:
                too_large = False
            if too_large:
                response.close()
                raise HTTPException(status_code=413, detail="A stock asset exceeds the 12 MB download limit.")
        written = 0
        try:
            with open(destination, "wb") as output:
                for chunk in response.iter_content(64 * 1024):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > MAX_ASSET_BYTES or total_downloaded + written > MAX_TOTAL_ASSET_BYTES:
                        raise HTTPException(status_code=413, detail="Stock downloads exceed the per-file or total size limit.")
                    output.write(chunk)
        finally:
            response.close()
        if written == 0:
            raise HTTPException(status_code=502, detail="Pixabay returned an empty asset.")
        return content_type, written
    raise HTTPException(status_code=502, detail="Pixabay asset redirected too many times.")


def load_caption_font(size):
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def wrap_caption(text, max_chars=28, max_lines=3):
    words = str(text or "").split()
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:max(0, max_chars - 1)].rstrip() + "…"
    return lines or [""]


def create_caption_overlay(text, destination):
    image = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = load_caption_font(58)
    lines = wrap_caption(text)
    line_height = 76
    panel_height = max(150, len(lines) * line_height + 58)
    top = 1920 - panel_height - 170
    draw.rounded_rectangle((64, top, 1016, top + panel_height), radius=28, fill=(0, 0, 0, 190))
    y = top + 28
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font, stroke_width=2)
        width = box[2] - box[0]
        draw.text(((1080 - width) / 2, y), line, font=font, fill=(255, 255, 255, 255), stroke_width=2, stroke_fill=(0, 0, 0, 255))
        y += line_height
    image.save(destination)


def create_fallback_visual(headline, scene_text, destination):
    image = Image.new("RGB", (1080, 1920))
    pixels = image.load()
    for y in range(1920):
        shade = int(14 + 24 * y / 1920)
        for x in range(1080):
            pixels[x, y] = (shade, shade + 3, shade + 10)
    draw = ImageDraw.Draw(image)
    title_font = load_caption_font(64)
    body_font = load_caption_font(42)
    y = 620
    for line in wrap_caption(headline, 24, 3):
        draw.text((70, y), line, font=title_font, fill="white")
        y += 88
    y += 70
    for line in wrap_caption(scene_text, 30, 5):
        draw.text((70, y), line, font=body_font, fill=(220, 225, 235))
        y += 62
    image.save(destination, quality=92)


def probe_audio_duration(ffmpeg, audio_path):
    result = subprocess.run([ffmpeg, "-i", str(audio_path), "-f", "null", "-"], capture_output=True, text=True, timeout=30)
    output = result.stderr or result.stdout
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
    if not match:
        raise HTTPException(status_code=502, detail="Could not determine the generated voiceover duration.")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def distribute_scene_durations(scenes, total_duration):
    weights = [max(len(str(scene.get("narration", "")).split()), 1) for scene in scenes]
    total_weight = sum(weights)
    return [total_duration * weight / total_weight for weight in weights]


def select_scene_assets(stock_assets, scene_number):
    candidates = [
        item for item in stock_assets
        if str(item.get("scene_number", "")) == str(scene_number) and item.get("asset_url")
    ]
    candidates.sort(key=lambda item: 0 if str(item.get("asset_type", "")).upper() == "STOCK_VIDEO" else 1)
    return candidates[0] if candidates else None


def build_scene_video_filter(asset_type, scene_index):
    """Apply gentle Ken Burns movement to stills while preserving real stock-video motion."""
    base = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,fps=30,setsar=1[prepared]"
    )
    if str(asset_type).upper() == "STOCK_VIDEO":
        return (
            base
            + ";[prepared]format=yuv420p[base]"
            + ";[base][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
        )

    # Vary the crop's starting bias so adjacent still scenes do not all move identically.
    x_biases = (0.38, 0.50, 0.62, 0.50)
    y_biases = (0.46, 0.54, 0.50, 0.50)
    position = (max(int(scene_index or 1) - 1, 0)) % len(x_biases)
    x_bias = x_biases[position]
    y_bias = y_biases[position]
    return (
        base
        + ";[prepared]zoompan="
        + "z='min(zoom+0.0007,1.08)':"
        + f"x='(iw-iw/zoom)*{x_bias}':"
        + f"y='(ih-ih/zoom)*{y_bias}':"
        + "d=1:s=1080x1920:fps=30,format=yuv420p[base]"
        + ";[base][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
    )


def run_ffmpeg(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Video rendering exceeded the four-minute processing limit.")
    if result.returncode != 0:
        detail = (result.stderr or "FFmpeg failed.")[-1800:]
        raise HTTPException(status_code=502, detail=f"FFmpeg rendering failed: {detail}")
    return result


def render_shorts(request):
    if not request.human_approved:
        raise HTTPException(status_code=409, detail="Human approval is required before rendering.")
    narration, scenes = extract_shorts_script(request.script)
    if request.stock_assets and not request.assets_licence_confirmed:
        raise HTTPException(status_code=409, detail="Confirm that you reviewed the selected asset licences by setting assets_licence_confirmed to true.")
    music_bytes = None
    if request.background_music_base64:
        if not request.music_licence_confirmed:
            raise HTTPException(status_code=409, detail="Confirm the background music licence before including it.")
        try:
            music_bytes = base64.b64decode(request.background_music_base64, validate=True)
        except (ValueError, TypeError):
            raise HTTPException(status_code=422, detail="background_music_base64 is not valid base64.")
        if not music_bytes or len(music_bytes) > MAX_MUSIC_BYTES:
            raise HTTPException(status_code=413, detail="Background music must be a non-empty file of at most 5 MB.")

    audio_request = AudioGenerationRequest(
        narration=narration, voice_id=request.voice_id, model_id=request.model_id,
        output_format="mp3_44100_128", stability=request.stability,
        similarity_boost=request.similarity_boost, style=request.style,
        use_speaker_boost=request.use_speaker_boost,
    )
    voiceover = synthesize_audio(audio_request, get_elevenlabs_api_key())
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    with tempfile.TemporaryDirectory(prefix="kicktale_shorts_") as temp:
        work = Path(temp)
        audio_path = work / "voiceover.mp3"
        audio_path.write_bytes(voiceover)
        duration = probe_audio_duration(ffmpeg, audio_path)
        if duration > 70:
            raise HTTPException(status_code=422, detail=f"Generated narration is {duration:.1f} seconds. Shorts rendering is limited to 70 seconds; shorten the narration.")
        scene_durations = distribute_scene_durations(scenes, duration)
        flat_assets = flatten_assets(request.stock_assets)
        total_downloaded = 0
        segment_paths = []
        warnings = []
        for index, scene in enumerate(scenes, 1):
            scene_dir = work / f"scene_{index:02d}"
            scene_dir.mkdir()
            caption = str(scene.get("on_screen_caption") or scene.get("narration") or request.headline)
            caption_path = scene_dir / "caption.png"
            create_caption_overlay(caption, caption_path)
            chosen = select_scene_assets(flat_assets, scene.get("scene_number", index))
            if chosen:
                asset_type = str(chosen.get("asset_type", "STOCK_VIDEO")).upper()
                suffix = ".mp4" if asset_type == "STOCK_VIDEO" else ".jpg"
                asset_path = scene_dir / f"asset{suffix}"
                content_type, size = download_pixabay_asset(chosen["asset_url"], asset_path, total_downloaded)
                total_downloaded += size
                if content_type.startswith("image/"):
                    asset_type = "STOCK_IMAGE"
                elif content_type.startswith("video/"):
                    asset_type = "STOCK_VIDEO"
                else:
                    asset_type = "STOCK_VIDEO" if suffix == ".mp4" else "STOCK_IMAGE"
            else:
                asset_type = "FALLBACK_GRAPHIC"
                asset_path = scene_dir / "fallback.jpg"
                create_fallback_visual(request.headline, caption, asset_path)
                warnings.append(f"Scene {index} used an original text graphic because no selected stock asset was supplied.")
            output_path = work / f"segment_{index:02d}.mp4"
            duration_arg = f"{scene_durations[index - 1]:.3f}"
            input_args = ["-stream_loop", "-1", "-i", str(asset_path)] if asset_type == "STOCK_VIDEO" else ["-loop", "1", "-i", str(asset_path)]
            command = [
                ffmpeg, "-y", *input_args, "-i", str(caption_path), "-t", duration_arg,
                "-filter_complex",
                build_scene_video_filter(asset_type, scene.get("scene_number", index)),
                "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "ultrafast",
                "-crf", "24", "-r", "30", "-pix_fmt", "yuv420p", str(output_path),
            ]
            run_ffmpeg(command)
            segment_paths.append(output_path)

        concat_file = work / "segments.txt"
        concat_file.write_text("".join("file '" + str(path).replace("'", "'\\''") + "'\n" for path in segment_paths), encoding="utf-8")
        silent_video = work / "silent.mp4"
        run_ffmpeg([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c", "copy", str(silent_video)])
        final_video = work / "kicktale-short.mp4"
        if music_bytes:
            music_path = work / "music.mp3"
            music_path.write_bytes(music_bytes)
            run_ffmpeg([
                ffmpeg, "-y", "-i", str(silent_video), "-i", str(audio_path), "-i", str(music_path),
                "-filter_complex", "[1:a]volume=1.0[voice];[2:a]volume=0.12[music];[voice][music]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac",
                "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final_video),
            ])
        else:
            run_ffmpeg([
                ffmpeg, "-y", "-i", str(silent_video), "-i", str(audio_path),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final_video),
            ])
        video_bytes = final_video.read_bytes()
        if not video_bytes:
            raise HTTPException(status_code=502, detail="The renderer produced an empty MP4.")
    return StreamingResponse(
        BytesIO(video_bytes), media_type="video/mp4",
        headers={
            "Content-Disposition": 'attachment; filename="kicktale-short.mp4"',
            "X-KICKTALE-Render-Version": APP_VERSION,
            "X-KICKTALE-Render-Duration": str(round(duration, 2)),
            "X-KICKTALE-Scene-Count": str(len(scenes)),
            "X-KICKTALE-Publishing-Authorized": "false",
            "X-KICKTALE-Warnings": str(len(warnings)),
        },
    )


@router.post("/render-approved-short")
def render_approved_short(request: ShortsRenderRequest):
    """Render one approved vertical YouTube Short and stream the finished MP4."""
    return render_shorts(request)
