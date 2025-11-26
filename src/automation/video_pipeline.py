"""High-level pipeline that automates short-form video creation and TikTok uploads.

The module stitches together:
- OpenAI Chat Completions for script + shot list generation
- OpenAI Images (DALL·E) for background visuals
- ElevenLabs for speech synthesis
- MoviePy for editing clips
- TikTok's Commercial Content Posting API for uploads

All network calls are optional: if the relevant API key is missing, the pipeline will
log a warning and return placeholder data so you can still exercise the rest of the
flow locally.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import requests
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips
from openai import OpenAI


LOGGER = logging.getLogger(__name__)


@dataclass
class Shot:
    """Represents a single visual beat in the final video."""

    text: str
    prompt: str
    image_path: Optional[Path] = None


@dataclass
class VideoAutomationConfig:
    """Bundle of configuration knobs to keep the pipeline flexible."""

    openai_api_key: Optional[str] = field(default=None)
    elevenlabs_api_key: Optional[str] = field(default=None)
    elevenlabs_voice_id: str = field(default="21m00Tcm4TlvDq8ikWAM")
    tiktok_access_token: Optional[str] = field(default=None)
    tiktok_open_id: Optional[str] = field(default=None)
    tiktok_upload_url: str = field(
        default="https://open-api.tiktok.com/share/video/upload/"
    )
    script_model: str = field(default="gpt-4o-mini")
    image_model: str = field(default="gpt-image-1")
    image_size: str = field(default="1024x576")
    output_width: int = field(default=1080)
    output_height: int = field(default=1920)
    output_fps: int = field(default=30)

    @classmethod
    def from_env(cls) -> "VideoAutomationConfig":
        """Create a config object by reading environment variables."""

        return cls(
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY"),
            elevenlabs_voice_id=os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"),
            tiktok_access_token=os.getenv("TIKTOK_ACCESS_TOKEN"),
            tiktok_open_id=os.getenv("TIKTOK_OPEN_ID"),
            script_model=os.getenv("SCRIPT_MODEL", "gpt-4o-mini"),
            image_model=os.getenv("IMAGE_MODEL", "gpt-image-1"),
            image_size=os.getenv("IMAGE_SIZE", "1024x576"),
        )


class VideoPipeline:
    """Encapsulates the end-to-end workflow."""

    def __init__(self, config: VideoAutomationConfig):
        self.config = config
        self.openai_client = (
            OpenAI(api_key=config.openai_api_key)
            if config.openai_api_key
            else None
        )

    # ------------------------------------------------------------------
    # Script + shot list generation
    # ------------------------------------------------------------------
    def generate_script_payload(self, topic: str) -> Dict[str, Any]:
        """Ask ChatGPT for a narration + structured shot list.

        Returns:
            A dict with shape {"narration": str, "shots": List[{"text", "prompt"}]}
        """

        if not self.openai_client:
            LOGGER.warning("OPENAI_API_KEY missing; returning a fallback script payload")
            return {
                "narration": "Here is a placeholder narration about %s." % topic,
                "shots": [
                    {
                        "text": "Intro headline explaining %s" % topic,
                        "prompt": "Bold futuristic typography over abstract shapes",
                    },
                    {
                        "text": "Key takeaway with iconography",
                        "prompt": "Clean icons on gradient background, cinematic lighting",
                    },
                ],
            }

        system_prompt = (
            "You are a creative director for short-form vertical videos. "
            "Return ONLY valid JSON."
        )
        user_prompt = f"""Создай динамичный ролик для TikTok на тему "{topic}".
        Верни JSON c ключами:
        - narration: 2-3 предложения, разговорный стиль
        - shots: массив из 3-5 объектов {{text, prompt}}
        text описывает, что показывается, prompt — художественное описание для генерации
        """
        response = self.openai_client.chat.completions.create(
            model=self.config.script_model,
            temperature=0.8,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        message = response.choices[0].message.content
        try:
            payload = json.loads(self._extract_json_block(message))
        except json.JSONDecodeError as exc:  # pragma: no cover - defensive
            raise ValueError(f"Model did not return valid JSON: {message}") from exc
        return payload

    @staticmethod
    def _extract_json_block(content: str) -> str:
        """Strip fences/code blocks if the model wrapped JSON in them."""

        content = content.strip()
        if content.startswith("```") and content.endswith("```"):
            lines = content.splitlines()
            return "\n".join(lines[1:-1])
        return content

    # ------------------------------------------------------------------
    # Visual generation
    # ------------------------------------------------------------------
    def generate_images(self, shots: Iterable[Shot], tmp_dir: Path) -> List[Shot]:
        """Download an image per shot using OpenAI Images."""

        resolved: List[Shot] = []
        for idx, shot in enumerate(shots):
            prompt = shot.prompt or shot.text
            if not self.openai_client:
                LOGGER.warning("OPENAI_API_KEY missing; using placeholder background")
                placeholder = self._create_placeholder_image(tmp_dir, idx, shot.text)
                resolved.append(Shot(text=shot.text, prompt=prompt, image_path=placeholder))
                continue

            result = self.openai_client.images.generate(
                model=self.config.image_model,
                prompt=prompt,
                size=self.config.image_size,
            )
            image_url = result.data[0].url
            file_path = tmp_dir / f"shot_{idx}.png"
            resp = requests.get(image_url, timeout=60)
            resp.raise_for_status()
            file_path.write_bytes(resp.content)
            resolved.append(Shot(text=shot.text, prompt=prompt, image_path=file_path))
        return resolved

    def _create_placeholder_image(self, tmp_dir: Path, idx: int, text: str) -> Path:
        """Create a simple solid-color image with text fallback."""

        from PIL import Image, ImageDraw  # lazy import to avoid hard dependency

        path = tmp_dir / f"placeholder_{idx}.png"
        img = Image.new("RGB", (self.config.output_width, self.config.output_height), "#111111")
        draw = ImageDraw.Draw(img)
        draw.text((40, 40), text[:100], fill="#f5f5f5")
        img.save(path)
        return path

    # ------------------------------------------------------------------
    # Speech synthesis
    # ------------------------------------------------------------------
    def synthesize_audio(self, narration: str, tmp_dir: Path) -> Path:
        """Call ElevenLabs to generate an audio narration."""

        audio_path = tmp_dir / "narration.mp3"
        if not self.config.elevenlabs_api_key:
            LOGGER.warning("ELEVENLABS_API_KEY missing; writing silent audio track")
            from moviepy.audio.AudioClip import AudioArrayClip
            import numpy as np

            duration_seconds = 5
            sample_rate = 44100
            silent = AudioArrayClip(
                np.zeros((duration_seconds * sample_rate, 2), dtype=np.float32),
                fps=sample_rate,
            )
            silent.write_audiofile(audio_path.as_posix())
            return audio_path

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.config.elevenlabs_voice_id}"
        headers = {
            "xi-api-key": self.config.elevenlabs_api_key,
            "accept": "audio/mpeg",
            "content-type": "application/json",
        }
        payload = {"text": narration, "voice_settings": {"stability": 0.4, "similarity_boost": 0.8}}
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        audio_path.write_bytes(resp.content)
        return audio_path

    # ------------------------------------------------------------------
    # Video assembly
    # ------------------------------------------------------------------
    def build_video(
        self,
        shots: List[Shot],
        audio_path: Path,
        output_path: Path,
    ) -> Path:
        """Combine generated images and narration into a vertical MP4."""

        audio_clip = AudioFileClip(audio_path.as_posix())
        per_clip = audio_clip.duration / max(len(shots), 1)
        clips: List[ImageClip] = []
        for shot in shots:
            if not shot.image_path:
                raise ValueError(f"Shot {shot.text} is missing an image")
            clip = (
                ImageClip(shot.image_path.as_posix())
                .set_duration(per_clip)
                .resize(height=self.config.output_height)
                .set_position("center")
            )
            clips.append(clip)
        video = concatenate_videoclips(clips, method="compose")
        video = video.set_audio(audio_clip)
        video.write_videofile(
            output_path.as_posix(),
            fps=self.config.output_fps,
            codec="libx264",
            audio_codec="aac",
        )
        return output_path

    # ------------------------------------------------------------------
    # TikTok upload
    # ------------------------------------------------------------------
    def upload_to_tiktok(self, video_path: Path, caption: str) -> Optional[Dict[str, Any]]:
        """Upload the final MP4 via TikTok's Commercial Content Posting API."""

        if not (self.config.tiktok_access_token and self.config.tiktok_open_id):
            LOGGER.warning("TikTok credentials missing; skipping upload step")
            return None

        with video_path.open("rb") as video_file:
            files = {"video": video_file}
            data = {
                "open_id": self.config.tiktok_open_id,
                "access_token": self.config.tiktok_access_token,
                "caption": caption[:150],
            }
            resp = requests.post(
                self.config.tiktok_upload_url,
                data=data,
                files=files,
                timeout=120,
            )
            resp.raise_for_status()
            LOGGER.info("Uploaded video to TikTok: %s", resp.json())
            return resp.json()

    # ------------------------------------------------------------------
    # Orchestration helper
    # ------------------------------------------------------------------
    def run(
        self,
        *,
        topic: str,
        output_path: Path,
        caption: Optional[str] = None,
        skip_upload: bool = False,
    ) -> Path:
        """High-level helper used by the CLI entrypoint."""

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            payload = self.generate_script_payload(topic)
            narration = payload["narration"]
            shots = [Shot(**shot_dict) for shot_dict in payload["shots"]]
            shots_with_images = self.generate_images(shots, tmp_dir)
            audio_path = self.synthesize_audio(narration, tmp_dir)
            final_path = self.build_video(shots_with_images, audio_path, output_path)
            if not skip_upload:
                caption_to_use = caption or narration[:150]
                self.upload_to_tiktok(final_path, caption_to_use)
            return final_path


def cli(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Automate TikTok video generation")
    parser.add_argument("topic", help="What should the video be about?")
    parser.add_argument(
        "--output",
        dest="output",
        default="/workspace/output.mp4",
        help="Path for the final MP4",
    )
    parser.add_argument(
        "--caption",
        dest="caption",
        default=None,
        help="Override the default caption (narration snippet)",
    )
    parser.add_argument(
        "--skip-upload",
        dest="skip_upload",
        action="store_true",
        help="Do not call the TikTok API; useful for local testing",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    config = VideoAutomationConfig.from_env()
    pipeline = VideoPipeline(config)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pipeline.run(
        topic=args.topic,
        output_path=output_path,
        caption=args.caption,
        skip_upload=args.skip_upload,
    )
    LOGGER.info("Video saved to %s", output_path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
