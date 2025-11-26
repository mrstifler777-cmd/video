#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v python >/dev/null 2>&1; then
  echo "Python 3 is required, but was not found in PATH." >&2
  exit 1
fi

TOPIC=${1:-"Тестовый ролик"}
OUTPUT=${2:-"${ROOT_DIR}/output.mp4"}
CAPTION=${3:-""}
SKIP_UPLOAD=${SKIP_UPLOAD:-1}

cat <<'BANNER'
=== TikTok automation bootstrap ===
This script will install Python dependencies and run the demo pipeline.
Provide arguments like:
  ./scripts/run_pipeline.sh "Тема ролика" /tmp/video.mp4 "Произвольный текст"
You can set SKIP_UPLOAD=0 to enable TikTok upload.
====================================
BANNER

printf "Installing/updating Python packages...\n"
python -m pip install --upgrade pip >/dev/null
python -m pip install -r requirements.txt

if [[ -z "${OPENAI_API_KEY:-}" ]]; then
  echo "[WARN] OPENAI_API_KEY is not set. The script will use placeholder shots." >&2
fi
if [[ -z "${ELEVENLABS_API_KEY:-}" ]]; then
  echo "[WARN] ELEVENLABS_API_KEY is not set. The audio track will be silent." >&2
fi
if [[ -z "${TIKTOK_ACCESS_TOKEN:-}" || -z "${TIKTOK_OPEN_ID:-}" ]]; then
  echo "[INFO] TikTok credentials missing; upload step will be skipped regardless of SKIP_UPLOAD." >&2
fi

CMD=(python -m src.main "$TOPIC" --output "$OUTPUT")
if [[ -n "$CAPTION" ]]; then
  CMD+=(--caption "$CAPTION")
fi
if [[ "${SKIP_UPLOAD}" != "0" ]]; then
  CMD+=(--skip-upload)
fi

echo "Running: ${CMD[*]}"
"${CMD[@]}"

echo "Done. Video is at $OUTPUT"
