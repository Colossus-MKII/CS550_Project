#!/usr/bin/env bash
# Install the local teaching demos only; resources are downloaded separately.
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
    printf '%s\n' 'Usage: bash learning/setup_mac.sh [/path/to/python3.12]' \
        'Requires native Apple Silicon Python 3.10-3.12. Creates/reuses the project .venv.'
    exit 0
fi
if [[ "$#" -gt 1 ]]; then
    printf '%s\n' 'Expected at most one argument: the Python executable.' >&2
    exit 2
fi

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"
bootstrap_python="${1:-${CS550_BOOTSTRAP_PYTHON:-python3.12}}"
lesson_python="$repo_dir/.venv/bin/python"

check_python() {
    "$1" -c 'import platform, sys
if platform.system() != "Darwin" or platform.machine() != "arm64":
    raise SystemExit("Use native Apple Silicon (arm64) Python; these pinned PyTorch Mac wheels do not support Intel/Rosetta Python.")
if not (3, 10) <= sys.version_info[:2] <= (3, 12):
    raise SystemExit("Use Python 3.10-3.12 for the pinned lessons.")'
}

if [[ ! -x "$lesson_python" ]]; then
    if [[ -e "$repo_dir/.venv" ]]; then
        printf '%s\n' 'The existing .venv has no Mac Python. Move it aside before setup; it has not been modified.' >&2
        exit 1
    fi
    check_python "$bootstrap_python"
    "$bootstrap_python" -m venv "$repo_dir/.venv"
fi
check_python "$lesson_python"

# The normal PyPI macOS wheels include the MPS backend; no CUDA wheel index.
"$lesson_python" -m pip install --index-url https://pypi.org/simple --upgrade pip setuptools wheel
"$lesson_python" -m pip install --index-url https://pypi.org/simple -r learning/requirements.txt
SAM2_BUILD_CUDA=0 "$lesson_python" -m pip install --no-build-isolation --no-deps \
    'https://github.com/facebookresearch/sam2/archive/2b90b9f5ceec907a1c18123530e92e794ad901a4.zip'
"$lesson_python" -m pip check

printf '%s\n' 'Mac demo environment is ready. From the repository root, download and verify the three demo resources:' \
    '  .venv/bin/python tools/download_project_resources.py' \
    '  .venv/bin/python -m learning.run --check' \
    'See learning/README.md for short YOLO/ByteTrack and SAM 2.1 runs.'
