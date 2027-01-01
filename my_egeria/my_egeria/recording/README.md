# Egeria Video Production & Automated Recording Suite

Automated video generation, slide rendering, terminal interaction recording, neural speech synthesis, and video assembly framework for the **Coco Pharmaceuticals Video Series** in `pyegeria` / `my_profile`.

---

## Series Architecture

The repository contains two complementary video suites:
1. **Practitioner Walkthrough (Callie Quartile - Episode 0)**: Recorded walkthrough of the `my_profile` app against a live Egeria: launch and reconnect, Change User, the main screen and getting around, to-dos, comments and bookmarks, Shop for Data and subscriptions, communities (join, like, rate, create), projects (details, linked projects, create, record progress, members and roles), teams (open, hierarchy, create, members, parent team), My Network, feedback, Technology Types and Edit Profile.
2. **Business Value Series (Episodes 1 through 7)**: 7 modular video blog episodes covering enterprise ROI and governance value propositions presented by authentic Coco Pharmaceuticals personas with unique regional accents and voices.

---

## Business Value Episodes & Persona Voice Roster

| Ep # | Title & Value Driver | Lead Persona & Role | Assigned Voice | Accent & Character |
|:---:|:---|:---|:---|:---|
| **0** | **Shop for Data & Governed Research** | Callie Quartile (Data Scientist) | `en-GB-SoniaNeural` | British English (Engaging & Clear) |
| **1** | **Automating Data Privacy & GDPR** | Faith Broker (Privacy Officer & HR) | `en-GB-LibbyNeural` | British English (Authoritative & Rigorous) |
| **2** | **Zero-Touch Data Stewardship** | Peter Profile (Lead Data Steward) | `en-GB-RyanNeural` | British English (Methodical & Enthusiastic) |
| **3** | **Clinical Data Provenance & Integrity** | Dr. Tessa Tube (Lead Clinical Researcher) | `en-US-AriaNeural` | American English (Academic & Authoritative) |
| **4** | **Supply Chain & ESG Sustainability** | Stew Faster (Manufacturing GM) | `en-AU-WilliamMultilingualNeural` | Australian English (Direct & Pragmatic) |
| **5** | **Business Glossaries & Architecture** | Erin Overview (Information Architect) | `en-US-JennyNeural` | American English (Strategic & Visionary) |
| **6** | **Forensic Auditing & Fraud Investigation** | Sidney Seeker (Lead Fraud Auditor) | `en-IE-ConnorNeural` | Irish English (Inquisitive & Sharp) |
| **7** | **The Executive Cockpit & Measuring ROI** | Jules Keeper (CDO) & Reggie Mint (CFO) | `en-GB-ThomasNeural` & `en-US-GuyNeural` | British Executive & American CFO |

---

## Directory Layout

```
recording/
├── episode_specs.py              # Narrative scripts, scene breakdowns & persona voice metadata
├── generate_series_videos.py     # Multi-episode video & slide generator (Episodes 1 to 7)
├── generate_voiceover.py         # Callie Quartile foundational walkthrough generator (Episode 0)
├── generate_episode_tapes.py     # Writes the Episodes 1-7 VHS tapes (tapes/) and runs them with vhs
├── record_episode_screens.py     # Drives My Profile headlessly as each Episodes 1-7 persona and captures screens
├── export_vault.py               # Copies the master videos (and optionally audio and slides) to pdr-vault
├── run_series.sh                 # Master CLI runner for the Business Value Video Series
├── run_recordings.sh             # Episode 0 runner: record scene tapes, narrate, assemble
├── scenes/scene2..11_*.tape       # Episode 0 VHS scene tapes, one per narrated scene
├── tapes/episode1..7_walkthrough.tape  # Episodes 1-7 VHS tapes, written by generate_episode_tapes.py
├── seed_demo_data.py             # Seeds Callie's demo content; --reset undoes on-camera changes, --study-project also sets up scene 8
├── delayed_proxy.py              # Stand-in for "Egeria starting up" in the Launch scene
├── record_demo.py                # Headless Textual Pilot automated SVG/PNG frame capture
├── BUSINESS_VALUE_SERIES_SCRIPTS.md  # The Episodes 1-7 scripts, for reading
├── README.md                     # This documentation guide
└── output/                       # Generated media: kept out of git
    ├── episode1/ ... episode7/   # Per-episode audio, 1080p slide PNGs, scene clips & master MP4s
    │   ├── audio/                # Scene MP3 voiceovers & full stitched episode audio
    │   ├── slides/               # 1080p Catppuccin Mocha slide cards
    │   └── videos_narrated/      # Assembled master MP4 episodes
    ├── audio/                    # Callie Quartile voiceover tracks
    ├── slides/                   # Callie Quartile intro/outro slides
    ├── captures/                 # Episode 0 scene screenshots, the quickest way to check a take
    ├── videos/                   # Raw raster terminal recordings from VHS
    └── videos_narrated/          # Callie Quartile assembled video blog master
```

---

## Rebuilding Episode 0 (Callie Quartile, My Profile walkthrough)

Needs the Egeria quickstart running on `https://localhost:9443` with the Coco Pharmaceuticals
sample people (calliequartile, erinoverview, tessatube, ...). From the repository root:

```bash
# 1. Once: seed Callie's to-dos, blog, journal, collection and peers, plus the community, project
#    and team posts, comments and ratings the scenes open (safe to re-run)
EGERIA_USER=calliequartile .venv/bin/python my_egeria/my_egeria/recording/seed_demo_data.py

# 2. Record the ten terminal scenes (each tape resets the previous take's changes first)
my_egeria/my_egeria/recording/run_recordings.sh --scenes      # or --scene 6 for one

# 3. Speak the narration, merge it with each scene and assemble the episode
my_egeria/my_egeria/recording/run_recordings.sh --assemble    # --merge-only reuses existing audio
```

Other `run_recordings.sh` options:

| Option | What it does |
| :--- | :--- |
| `--reset` | Undo the previous take's on-camera changes (to-do, joined community, project, team, ...) |
| `--narrate` | Generate the voiceover and merge it with the scene videos, without assembling the episode |
| `--audio-only` | Generate the spoken MP3 tracks only |
| `--all` | Record every scene, then narrate and assemble the episode |
| `--export-vault [PATH]` | Also export the master video to pdr-vault (with `--narrate`, `--assemble`, `--merge-only` or `--all`) |

The master is `output/videos_narrated/coco_pharma_my_profile_complete_video_blog.mp4`. The narration
for every scene is in `generate_voiceover.py` (`SCENES`); a tape's pauses follow its scene's
narration, so re-time the tape after changing the words. Scene tapes write their screenshots to
`output/captures/`, which is the quickest way to check a take.

---

## Generating & Rebuilding Video Episodes

### 1. Generate the Entire Business Value Series (Episodes 1–7)
```bash
./my_egeria/my_egeria/recording/run_series.sh --all
```

### 2. Generate and Automatically Export to `pdr-vault`
```bash
# Generate all episodes and auto-sync master videos to the shared vault
./my_egeria/my_egeria/recording/run_series.sh --all --export-vault

# Generate a single episode and auto-sync with all audio/slide assets
./my_egeria/my_egeria/recording/run_series.sh --episode 1 --export-vault --all-assets
```

### 3. Generate an Individual Episode
```bash
# Generate Episode 1 (Faith Broker - Data Privacy)
./my_egeria/my_egeria/recording/run_series.sh --episode 1

# Generate Episode 2 (Peter Profile - Stewardship)
./my_egeria/my_egeria/recording/run_series.sh --episode 2

# Generate Episode 4 (Stew Faster - Supply Chain)
./my_egeria/my_egeria/recording/run_series.sh --episode 4
```

### 4. Record Screen Captures, or List the Episodes
```bash
# Capture the app's screens headlessly as each persona first (record_episode_screens.py), then generate
./my_egeria/my_egeria/recording/run_series.sh --episode 1 --record

# Capture the screens only
./my_egeria/my_egeria/recording/run_series.sh --all --record-only

# List the episodes
./my_egeria/my_egeria/recording/run_series.sh --list
```

### 5. Generate Audio Tracks or Slide Cards Only
```bash
# Audio tracks only
./my_egeria/my_egeria/recording/run_series.sh --all --audio-only

# Slide cards only
./my_egeria/my_egeria/recording/run_series.sh --all --slides-only
```

---

## Centralized Video Vault Synchronization (`pdr-vault`)

To prevent repository bloat while providing a certified, single source of truth for distribution, master video exports and media assets are synchronized to the shared `pdr-vault` repository.

### 1. On-Demand Vault Synchronization
Run the standalone vault exporter anytime to sync master videos to the vault:
```bash
# Default destination (see the resolution order below)
uv run python my_egeria/my_egeria/recording/export_vault.py

# Custom vault location
uv run python my_egeria/my_egeria/recording/export_vault.py --vault-path /Volumes/pdr-vault

# Export all media assets (master MP4s, per-scene audio MP3s, slide PNGs)
uv run python my_egeria/my_egeria/recording/export_vault.py --all-assets

# Dry-run preview
uv run python my_egeria/my_egeria/recording/export_vault.py --dry-run
```

### 2. Destination Resolution Hierarchy
The exporter automatically resolves the vault target in the following order:
1. Explicit `--vault-path` or `--export-vault <path>` CLI argument
2. The `PDR_VAULT_PATH`, `EGERIA_VAULT_PATH` or `EGERIA_RECORDING_VAULT` environment variable, checked in that order
3. The first of these folders that exists:
   - `~/Library/Mobile Documents/com~apple~CloudDocs/PDR 2/pdr-vault/Peter Videos` (iCloud Drive)
   - `~/Library/Mobile Documents/com~apple~CloudDocs/PDR 2/pdr-vault` (iCloud Drive)
   - `/Volumes/pdr-vault` (if mounted)
   - `/Users/Shared/pdr-vault`
   - `~/pdr-vault`
   - `/Volumes/Shared/pdr-vault`
4. Otherwise `/Users/Shared/pdr-vault`

### 3. Vault Structure & Metadata Index
Upon synchronization, `export_vault.py` writes a `README.md` and `vault_manifest.json` inside the vault directory with file checksums, sizes, durations, and episode personas:
```
pdr-vault/
├── README.md               # Vault index catalog and playback guidance
├── vault_manifest.json     # Machine-readable sync manifest with checksums
├── videos/                 # 1080p Master MP4 video episodes
├── audio/                  # (Optional) Synthesized neural voiceover MP3 tracks
└── slides/                 # (Optional) 1080p Catppuccin Mocha slide PNGs
```

---

## How to Play and View the Rendered Videos

On macOS, you can launch the completed MP4 video files directly in QuickTime Player or open their folders in Finder:

```bash
# Episode 1: Faith Broker (Data Privacy & GDPR)
open my_egeria/my_egeria/recording/output/episode1/videos_narrated/coco_pharma_episode_1_faith_broker.mp4

# Episode 2: Peter Profile (Zero-Touch Stewardship)
open my_egeria/my_egeria/recording/output/episode2/videos_narrated/coco_pharma_episode_2_peter_profile.mp4

# Episode 3: Dr. Tessa Tube (Clinical Data Provenance)
open my_egeria/my_egeria/recording/output/episode3/videos_narrated/coco_pharma_episode_3_dr_tessa_tube.mp4

# Episode 4: Stew Faster (Supply Chain & ESG Sustainability)
open my_egeria/my_egeria/recording/output/episode4/videos_narrated/coco_pharma_episode_4_stew_faster.mp4

# Episode 5: Erin Overview (Business Glossaries & Architecture)
open my_egeria/my_egeria/recording/output/episode5/videos_narrated/coco_pharma_episode_5_erin_overview.mp4

# Episode 6: Sidney Seeker (Forensic Auditing & Fraud Investigation)
open my_egeria/my_egeria/recording/output/episode6/videos_narrated/coco_pharma_episode_6_sidney_seeker.mp4

# Episode 7: Jules Keeper & Reggie Mint (The Executive Cockpit & ROI)
open my_egeria/my_egeria/recording/output/episode7/videos_narrated/coco_pharma_episode_7_jules_keeper_reggie_mint.mp4

# Open the Master Episodes Folder in macOS Finder
open my_egeria/my_egeria/recording/output
```

---

## Required Toolchain & Dependencies

- **Python Environment**: `uv pip install edge-tts Pillow textual rich`
- **System CLI Utilities (Homebrew)**: `brew install vhs ffmpeg ttyd`
- **Container / Video Standards**: 1080p H.264 video (`yuv420p`), 48kHz stereo AAC audio, QuickTime `-bf 0` stream safety, and `faststart` metadata for instant seeking.
