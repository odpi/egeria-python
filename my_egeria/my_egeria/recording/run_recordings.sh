#!/usr/bin/env bash
# ==============================================================================
# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# Automated Terminal Recording Runner for My Profile Video
# Series: Coco Pharmaceuticals Data Governance Journey (Callie Quartile)
#
# Each scene tape (scenes/scene2..11_*.tape) resets the on-camera changes itself
# (seed_demo_data.py --reset) and launches My Profile as calliequartile, so any
# scene can be re-recorded on its own. Seed the demo content once beforehand:
#   EGERIA_USER=calliequartile .venv/bin/python my_egeria/my_egeria/recording/seed_demo_data.py
#
# Author: Peter Coldicott
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
OUTPUT_DIR="${SCRIPT_DIR}/output"
VIDEOS_DIR="${OUTPUT_DIR}/videos"
CAPTURES_DIR="${OUTPUT_DIR}/captures"

mkdir -p "${VIDEOS_DIR}" "${CAPTURES_DIR}"

export EGERIA_USER="${EGERIA_USER:-calliequartile}"
export EGERIA_USER_PASSWORD="${EGERIA_USER_PASSWORD:-secret}"

print_header() {
    echo "========================================================================"
    echo " My Profile — Automated Terminal Recording Suite"
    echo " Persona: Callie Quartile (Data Scientist, Coco Pharmaceuticals)"
    echo "========================================================================"
    echo " Output directory: ${OUTPUT_DIR}"
    echo " Egeria User:      ${EGERIA_USER}"
    echo "========================================================================"
}

check_vhs() {
    if ! command -v vhs &>/dev/null; then
        echo "[ERROR] Charm's 'vhs' CLI is not on your PATH."
        echo "  • macOS:         brew install vhs ffmpeg ttyd"
        echo "  • Debian/Ubuntu: sudo apt-get install ffmpeg ttyd && go install github.com/charmbracelet/vhs@latest"
        exit 1
    fi
}

run_tape() {
    local tape_file="$1"
    echo ""
    echo ">>> Recording $(basename "${tape_file}" .tape) ..."
    # the tapes write output/videos/*.mp4 and output/captures/*.png relative to this folder
    (cd "${SCRIPT_DIR}" && vhs "${tape_file}")
}

reset_demo_state() {
    (cd "${REPO_ROOT}" && .venv/bin/python "${SCRIPT_DIR}/seed_demo_data.py" --reset)
}

run_scenes_all() {
    check_vhs
    echo "Recording all scene tapes (Scenes 2 to 11)..."
    for scene_tape in "${SCRIPT_DIR}/scenes"/scene*.tape; do
        run_tape "${scene_tape}"
    done
    reset_demo_state
}

run_scene() {
    local num="$1"
    check_vhs
    local files=("${SCRIPT_DIR}/scenes/scene${num}_"*.tape)
    if [[ -f "${files[0]}" ]]; then
        run_tape "${files[0]}"
        reset_demo_state
    else
        echo "[ERROR] No tape found for scene number: ${num}"
        exit 1
    fi
}

run_voiceover() {
    # edge-tts and pillow aren't project dependencies, so bring them in for this run only
    (cd "${REPO_ROOT}" && uv run --with edge-tts --with pillow python "${SCRIPT_DIR}/generate_voiceover.py" \
        --tts edge --output-dir "${OUTPUT_DIR}" "$@")
}

usage() {
    echo "Usage: $0 [OPTION]"
    echo ""
    echo "Recording Options:"
    echo "  --scenes              Record every scene tape (Scenes 2 to 11)"
    echo "  --scene <2-11>        Record one scene tape (e.g. $0 --scene 5)"
    echo "  --reset               Undo the on-camera changes (to-do, joined community, project, team, ...)"
    echo ""
    echo "Voiceover & Assembly Options:"
    echo "  --narrate             Generate the voiceover and merge it with the scene videos"
    echo "  --assemble            As --narrate, then assemble the complete episode (Scenes 0-12)"
    echo "  --merge-only          Re-merge and assemble using the existing audio (no new speech)"
    echo "  --audio-only          Generate the spoken MP3 tracks only"
    echo "  --export-vault [PATH] Also export the master videos to pdr-vault"
    echo ""
    echo "Master Workflow:"
    echo "  --all                 Record every scene, then narrate and assemble the episode"
    echo "  --help                Display this help message"
    echo ""
}

print_header

COMMAND=""
SCENE_NUM=""
VAULT_ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --export-vault)
            if [[ $# -gt 1 && ! "$2" =~ ^-- ]]; then
                VAULT_ARGS=(--export-vault "$2"); shift 2
            else
                VAULT_ARGS=(--export-vault); shift
            fi
            ;;
        --scenes|--reset|--narrate|--assemble|--merge-only|--audio-only|--all)
            COMMAND="$1"; shift
            ;;
        --scene)
            COMMAND="--scene"; SCENE_NUM="${2:-}"; shift 2
            ;;
        --help|-h)
            usage; exit 0
            ;;
        *)
            echo "[ERROR] Unknown option: $1"; usage; exit 1
            ;;
    esac
done

case "${COMMAND}" in
    --scenes)     run_scenes_all ;;
    --scene)
        if [[ -z "${SCENE_NUM}" ]]; then
            echo "[ERROR] --scene requires a scene number (2 to 11)"; exit 1
        fi
        run_scene "${SCENE_NUM}"
        ;;
    --reset)      reset_demo_state ;;
    --narrate)    run_voiceover "${VAULT_ARGS[@]+"${VAULT_ARGS[@]}"}" ;;
    --assemble)   run_voiceover --assemble "${VAULT_ARGS[@]+"${VAULT_ARGS[@]}"}" ;;
    --merge-only) run_voiceover --merge-only --assemble "${VAULT_ARGS[@]+"${VAULT_ARGS[@]}"}" ;;
    --audio-only) run_voiceover --audio-only ;;
    --all)
        run_scenes_all
        run_voiceover --assemble "${VAULT_ARGS[@]+"${VAULT_ARGS[@]}"}"
        ;;
    "")           usage; exit 0 ;;
esac

echo ""
echo "========================================================================"
echo " Recording session completed successfully!"
echo " Check artifacts in: ${OUTPUT_DIR}"
echo "========================================================================"
