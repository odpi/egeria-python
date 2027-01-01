#!/usr/bin/env python3
"""
SPDX-License-Identifier: Apache-2.0
Copyright Contributors to the ODPi Egeria project.

Automated Voiceover & Video Assembly Pipeline for My Profile Video Blog.

Series: Coco Pharmaceuticals Data Governance Journey
Persona: Callie Quartile (Data Scientist)
Companion Script: VIDEO_SCRIPT_DRAFT.md

Features:
- Extracts scene narration dialogue from VIDEO_SCRIPT_DRAFT.md
- Generates high-quality TTS audio tracks using edge-tts (Azure Neural) or macOS say
- Automatically matches audio and terminal video durations (with smart frame freezing/padding)
- Merges voiceover tracks with VHS terminal recordings into 1080p narrated MP4s
- Generates visual title cards and intro/outro slides for full episode assembly
- Assembles complete multi-scene video episodes with seamless transitions

Author: Peter Coldicott
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[2]
DOCS_SCRIPT = SCRIPT_DIR.parent / "VIDEO_SCRIPT_DRAFT.md"
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "output"

DEFAULT_EDGE_VOICE = "en-GB-SoniaNeural"
DEFAULT_SAY_VOICE = "Flo (English (UK))"


def slugify(text: str) -> str:
    """Convert a title to a clean filename slug."""
    text = text.lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


@dataclass
class SceneSpec:
    """One scene of the My Profile video: its dialogue, scene type (camera, slide or terminal), source video and optional slide text/callouts."""
    number: int
    title: str
    dialogue: str
    scene_type: str  # "camera", "slide", or "terminal"
    video_file: Optional[str] = None
    slide_title: Optional[str] = None
    slide_subtitle: Optional[str] = None
    callouts: Optional[List[str]] = None


# Structured scene dialogue; VIDEO_SCRIPT_DRAFT.md is the readable version of the same script.
# Terminal scenes play the matching recording from scenes/ (run_recordings.sh --scenes); camera and
# slide scenes are rendered as title cards.
SCENES: Dict[int, SceneSpec] = {
    0: SceneSpec(
        number=0,
        title="Cold Open & Introduction",
        dialogue=(
            "Hi, I'm Callie Quartile, a data scientist at Coco Pharmaceuticals. "
            "I build treatment response models for our clinical trials and AI pilot teams. "
            "You may have seen My Profile before: it's my personal window onto Egeria. "
            "It has come a long way since then. "
            "I can now run a project from start to finish, work with my teams, and see how it all fits together, "
            "and every screen opens in a moment. "
            "So let me take you round the latest version."
        ),
        scene_type="camera",
        slide_title="Coco Pharmaceuticals",
        slide_subtitle="Better Data for Everyone — Powered by Egeria\nMeeting Egeria Through My Profile: What's New",
        callouts=[
            "Callie Quartile — Data Scientist",
            "Clinical Trials & AI Pilot Teams",
        ],
    ),
    1: SceneSpec(
        number=1,
        title="Why My Profile",
        dialogue=(
            "Jules Keeper, our Chief Data Officer, likes to say that governance only works "
            "when responsibilities belong to named roles with real people in them. "
            "Egeria already knows my roles, my teams, the communities and projects I belong to, "
            "and the people I work with. "
            "My Profile brings all of that into one fast, keyboard-driven screen, "
            "where I can see it, keep it up to date, and act on it."
        ),
        scene_type="slide",
        slide_title="One Place for My Part in Governance",
        slide_subtitle="Roles, teams, communities, projects and colleagues, kept in Egeria",
        callouts=[
            "Jules Keeper — CDO: responsibilities belong to named roles",
            "Tessa Tube — Lead Researcher, Clinical Trials Team",
            "Erin Overview — Information Architect, Data Science community",
            "Peter Profile & Faith Broker — data definitions and privacy",
        ],
    ),
    2: SceneSpec(
        number=2,
        title="Launch, Reconnect & Change User",
        dialogue=(
            "When I start My Profile, I'm greeted by name while my profile loads in the background. "
            "If Egeria isn't running yet, it doesn't give up. "
            "It shows where it is trying to connect and why it failed, and tries again every ten seconds, "
            "so I can start the app first and the platform afterwards. "
            "Once Egeria answers, my profile appears. "
            "Change User lets a colleague sign in with their own user and password, "
            "checked with Egeria before anything changes. "
            "I'll stay as myself and continue."
        ),
        scene_type="terminal",
        video_file="scene2_launch_and_startup.mp4",
        slide_title="Launch, Reconnect & Change User",
        callouts=["Waits for Egeria and retries every 10 seconds", "Profile loads in the background",
                  "Change User, checked with Egeria first"],
    ),
    3: SceneSpec(
        number=3,
        title="The Main Screen & Getting Around",
        dialogue=(
            "This is my home screen, and every panel comes live from Egeria. "
            "Along the top are my communities, my collections, and the menu of everything else My Profile can do. "
            "Below are my roles and my teams, then my blog, my journal and my to-dos, "
            "and at the bottom, my user identity and my projects. "
            "Getting around is simple. Tab moves from panel to panel, and the arrow keys move within one. "
            "Enter opens whatever is highlighted: a community, a team, a project, or the team behind one of my roles. "
            "Escape takes me back a step, and Q brings me straight home from almost anywhere. "
            "The keys I can use are always listed along the bottom, "
            "and the header shows my Karma Points, which Egeria awards as I contribute."
        ),
        scene_type="terminal",
        video_file="scene3_main_dashboard.mp4",
        slide_title="The Main Screen & Getting Around",
        callouts=[
            "Live panels from Egeria",
            "Tab and arrows to move, Enter to open",
            "Escape goes back, Q goes home",
            "Keys for each screen along the bottom",
            "Karma Points",
        ],
    ),
    4: SceneSpec(
        number=4,
        title="Everyday Curation: To-Dos, Comments & Bookmarks",
        dialogue=(
            "Keeping metadata current has to fit into my normal day. "
            "Control T opens the highlighted table for editing, and Control N adds a row. "
            "Here I'll add a to-do to book the patient cohort review, and back on the main screen it's already there. "
            "Control O shows the comments on any row, and Control N adds one, "
            "so the discussion stays attached to the work it's about. "
            "Control K bookmarks a row, and Control B opens my bookmarks, "
            "which Egeria keeps in a private collection of my own."
        ),
        scene_type="terminal",
        video_file="scene4_curation_todos_comments.mp4",
        slide_title="Everyday Curation",
        callouts=["Ctrl+T Edit Table / Ctrl+N Add Row", "Ctrl+O Comments / Ctrl+N Add Comment",
                  "Ctrl+K Bookmark / Ctrl+B Bookmarks"],
    ),
    5: SceneSpec(
        number=5,
        title="Shop for Data & Subscriptions",
        dialogue=(
            "When I need data, I go shopping. "
            "Catalogs and Shop for Data brings together Egeria's glossaries, digital product catalogs, "
            "data dictionaries, business domains and root collections. "
            "Pressing Enter on a catalog shows what's inside it: families of products, and the products in each. "
            "Here's the list of our locations, with everything I need to know about it, "
            "and the first rows of its data, so I can see what I'd be getting. "
            "It's just what I need to map our trial sites, so Control U subscribes to it, "
            "and Egeria links the subscription to the product, and to me. "
            "Back in the shop, Control G searches the glossary terms; let's look for hospital. "
            "And my subscriptions are always listed under Subscriptions in the menu."
        ),
        scene_type="terminal",
        video_file="scene5_shop_for_data.mp4",
        slide_title="Shop for Data",
        callouts=[
            "Five catalogs in one marketplace",
            "Products, with their details and sample data",
            "Ctrl+U Subscribe",
            "Ctrl+G Glossary search",
            "Subscriptions",
        ],
    ),
    6: SceneSpec(
        number=6,
        title="Working with Communities",
        dialogue=(
            "Communities are where people with shared interests work together. "
            "Work with Communities lists the ones I belong to, directly or through a role, and helps me find others. "
            "I'll join the observability special interest group as a contributor. "
            "Opening a community shows its latest blog posts, its members, its resources and the comments on it. "
            "Erin has posted about our shared feature store, and Tessa has asked a question. "
            "I can like Erin's post with Control L, and rate it with Control R, with stars and a short review. "
            "And Control T creates a brand new community, with me taking whatever part I choose."
        ),
        scene_type="terminal",
        video_file="scene6_communities.mp4",
        slide_title="Working with Communities",
        callouts=["Find and join communities", "Blog posts, members, resources, comments",
                  "Ctrl+L Like / Ctrl+R Rate", "Ctrl+T Create a community"],
    ),
    7: SceneSpec(
        number=7,
        title="Working with Projects",
        dialogue=(
            "Work with Projects lists the projects I belong to, and helps me find others to join. "
            "This is the GHG calculators project, which I manage. "
            "It opens straight away, and each list fills in as Egeria answers. "
            "At the top are its details, such as its status, its dates and its mission. "
            "Below are its blog, its team, its resources and its comments, "
            "where Tessa has asked us to include laboratory energy use. "
            "Control L shows the linked projects: what this one is part of, any sub-projects, "
            "and the projects that depend on it. I can follow the chain as far as it goes, and open any of them. "
            "To start something new, Control T creates a project. "
            "Here's a study for our oncology treatment response model, with me as its leader."
        ),
        scene_type="terminal",
        video_file="scene7_projects.mp4",
        slide_title="Working with Projects",
        callouts=[
            "Details, blog, team, resources and comments",
            "Ctrl+L Linked projects: hierarchy and dependencies",
            "Ctrl+T Create a project",
            "Find and join projects",
        ],
    ),
    8: SceneSpec(
        number=8,
        title="Leading a Project",
        dialogue=(
            "Because I lead this study, I can run it from right here. "
            "Control E records progress. I'll make it active, say it's on track, "
            "switch on started today, and add a note. "
            "The details change, and the same update is posted to the project's blog, so everyone can follow along. "
            "With the members list selected, Control N adds someone to the team. "
            "I'll find Tessa Tube, and add her as a contributor. "
            "Control A opens the project's roles, where I can define a role, like model reviewer, and appoint people to it. "
            "And Control T edits any of the details. "
            "Only a project's leaders can make these changes, and it always keeps at least one."
        ),
        scene_type="terminal",
        video_file="scene8_leading_a_project.mp4",
        slide_title="Leading a Project",
        callouts=[
            "Ctrl+E Record progress, posted to the blog",
            "Ctrl+N Add members / Ctrl+A Project roles",
            "Ctrl+T Edit the details",
            "Leaders only, and always at least one",
        ],
    ),
    9: SceneSpec(
        number=9,
        title="Working with Teams",
        dialogue=(
            "Teams work the same way. Here's the Clinical Trials Team, led by Tessa Tube, "
            "with its members, its roles, its blog and its comments. "
            "Tessa has posted that the week twelve results are in, and anyone can post, comment or give feedback. "
            "Control L shows where the team sits, from the top of Coco Pharmaceuticals right down to us. "
            "I can find other teams and join them, or start one of my own. "
            "Control T creates the Oncology Modelling Team, and I'm its leader. "
            "So now I can add Peter Profile as a member, "
            "give the team its own named roles, and choose which team it's part of: the Salk Lab Team."
        ),
        scene_type="terminal",
        video_file="scene9_teams.mp4",
        slide_title="Working with Teams",
        callouts=[
            "Members, roles, blog and comments",
            "Ctrl+L Hierarchy, from the top of the company down",
            "Ctrl+T Create a team and lead it",
            "Members, named roles and parent team",
        ],
    ),
    10: SceneSpec(
        number=10,
        title="My Network & Feedback",
        dialogue=(
            "My Network is the people I work with most. "
            "Control O shows a colleague's details, such as how to contact them. "
            "To add someone, I search by name, choose them, and add a nickname and a note about how we work together. "
            "Here's Faith Broker, our privacy officer. "
            "And if anything in My Profile could be better, Control F leaves feedback from any screen, "
            "stored in Egeria along with the screen I was on."
        ),
        scene_type="terminal",
        video_file="scene10_network_feedback.mp4",
        slide_title="My Network & Feedback",
        callouts=["Peers with nicknames and notes", "Ctrl+O Person details", "Ctrl+F Feedback from any screen"],
    ),
    11: SceneSpec(
        number=11,
        title="Technology Types, Profile & Browser",
        dialogue=(
            "For more technical colleagues, Technology Types browses every kind of technology Egeria understands. "
            "Selecting one shows its catalog templates, for creating new elements, "
            "and the governance action processes it supports, which I can start from right here. "
            "Edit Profile keeps my own details up to date. "
            "And My Profile also runs in a web browser, with serve my profile."
        ),
        scene_type="terminal",
        video_file="scene11_tech_types_profile.mp4",
        slide_title="Technology Types, Profile & Browser",
        callouts=["Templates and governance action processes", "Edit Profile", "serve_my_profile in a browser"],
    ),
    12: SceneSpec(
        number=12,
        title="Wrap-Up & Call to Action",
        dialogue=(
            "That's the latest My Profile: my roles, teams, communities, projects and colleagues, "
            "my data shopping and my everyday curation, all in one place, all kept in Egeria, "
            "and all just a few keystrokes away. "
            "It's open source, in the egeria-python project. "
            "Run my profile, connect it to the Coco Pharmaceuticals demo, and try it for yourself. "
            "Thanks for watching!"
        ),
        scene_type="camera",
        slide_title="Better Data for Everyone",
        slide_subtitle="Open Metadata & Governed Productivity with Egeria\nhttps://egeria-project.org\nhttps://github.com/odpi/egeria-python",
        callouts=["Launch: uv run my_profile", "Browser: uv run serve_my_profile"],
    ),
}


class VoiceoverSynthesizer:
    """Handles text-to-speech synthesis using edge-tts or macOS say."""

    def __init__(self, backend: str = "auto", voice: Optional[str] = None, rate: str = "+0%"):
        """Resolve the TTS backend and pick its default voice unless one is given; rate is an edge-tts rate adjustment such as '+5%'."""
        self.backend = self._resolve_backend(backend)
        self.voice = voice or (DEFAULT_EDGE_VOICE if self.backend == "edge" else DEFAULT_SAY_VOICE)
        self.rate = rate

    def _resolve_backend(self, backend: str) -> str:
        """Map a backend name to 'edge' or 'say'; for 'auto', prefer edge-tts if importable, else macOS say if present, else edge."""
        if backend in ("edge", "edge-tts"):
            return "edge"
        if backend in ("say", "macos"):
            return "say"
        # Auto-detect
        try:
            import edge_tts  # noqa: F401

            return "edge"
        except ImportError:
            if shutil.which("say"):
                return "say"
            return "edge"

    async def synthesize(self, text: str, output_path: Path) -> Path:
        """Synthesize text to output_path with the configured backend, creating the parent directory; returns output_path."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if self.backend == "edge":
            await self._synthesize_edge(text, output_path)
        else:
            self._synthesize_say(text, output_path)
        return output_path

    async def _synthesize_edge(self, text: str, output_path: Path) -> None:
        """Synthesize with the edge_tts library, or with the edge-tts CLI if the library cannot be imported."""
        try:
            import edge_tts

            communicate = edge_tts.Communicate(text=text, voice=self.voice, rate=self.rate)
            await communicate.save(str(output_path))
        except ImportError:
            # Fallback to CLI
            cmd = [
                "edge-tts",
                "--voice",
                self.voice,
                "--text",
                text,
                "--write-media",
                str(output_path),
            ]
            if self.rate and self.rate != "+0%":
                cmd.extend(["--rate", self.rate])
            subprocess.run(cmd, check=True, capture_output=True)

    def _synthesize_say(self, text: str, output_path: Path) -> None:
        """Synthesize with macOS `say` into an AIFF file, convert it to MP3 at output_path with ffmpeg, then delete the AIFF."""
        aiff_path = output_path.with_suffix(".aiff")
        cmd_say = ["say", "-v", self.voice, "-o", str(aiff_path), text]
        subprocess.run(cmd_say, check=True)

        # Convert AIFF to MP3 with ffmpeg
        cmd_ffmpeg = [
            "ffmpeg",
            "-y",
            "-i",
            str(aiff_path),
            "-codec:a",
            "libmp3lame",
            "-qscale:a",
            "2",
            str(output_path),
        ]
        subprocess.run(cmd_ffmpeg, check=True, capture_output=True)
        if aiff_path.exists():
            aiff_path.unlink()


def render_slide_image(scene: SceneSpec, output_png: Path) -> Path:
    """Render a high-resolution 1080p slide PNG image using Pillow."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        # Fallback if Pillow is not available
        return output_png

    width, height = 1920, 1080
    img = Image.new("RGB", (width, height), color=(17, 17, 27))  # #11111b
    draw = ImageDraw.Draw(img)

    # Outer card
    draw.rounded_rectangle([(80, 80), (1840, 1000)], radius=24, fill=(24, 24, 37), outline=(49, 50, 68), width=4)

    # Accent pill
    draw.rounded_rectangle([(140, 140), (152, 250)], radius=6, fill=(137, 180, 250))

    # Helper to load system fonts
    def get_font(size: int, mono: bool = False, bold: bool = False):
        """Return the first available system font (monospace, bold or regular) at the given size, or Pillow's default font."""
        font_candidates = []
        if mono:
            font_candidates = [
                "/System/Library/Fonts/Menlo.ttc",
                "/System/Library/Fonts/SFCompactMono.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            ]
        elif bold:
            font_candidates = [
                "/System/Library/Fonts/HelveticaNeue-Bold.otf",
                "/System/Library/Fonts/Helvetica.ttc",
                "/Library/Fonts/Arial Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            ]
        else:
            font_candidates = [
                "/System/Library/Fonts/Helvetica.ttc",
                "/Library/Fonts/Arial.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            ]
        for fpath in font_candidates:
            if os.path.exists(fpath):
                try:
                    return ImageFont.truetype(fpath, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    font_brand = get_font(52, bold=True)
    font_series = get_font(26)
    font_scene = get_font(40, bold=True)
    font_body = get_font(28)
    font_box_header = get_font(22, mono=True, bold=True)
    font_box_content = get_font(22, mono=True)
    font_footer = get_font(20)

    title = scene.slide_title or scene.title
    subtitle = scene.slide_subtitle or ""

    # Brand Title
    draw.text((180, 150), title, fill=(205, 214, 244), font=font_brand)
    draw.text((180, 215), "Coco Pharmaceuticals Data Governance Journey • Video Blog", fill=(166, 173, 200), font=font_series)

    # Separator line
    draw.line([(140, 280), (1780, 280)], fill=(49, 50, 68), width=3)

    # Scene Title & Subtitle
    draw.text((140, 320), f"Scene {scene.number}: {scene.title}", fill=(137, 180, 250), font=font_scene)

    # Multiline Subtitle
    curr_y = 390
    for line in subtitle.split("\n"):
        if line.strip():
            draw.text((140, curr_y), line.strip(), fill=(186, 194, 222), font=font_body)
            curr_y += 45

    # Key Focus Box
    if scene.callouts:
        line_height = 42
        num_callouts = len(scene.callouts)
        box_content_height = 40 + (num_callouts * line_height)
        box_height = max(box_content_height + 50, 180)
        box_y1 = min(max(curr_y + 40, 540), 900 - box_height)
        box_y2 = box_y1 + box_height
        draw.rounded_rectangle([(140, box_y1), (1780, box_y2)], radius=16, fill=(17, 17, 27), outline=(69, 71, 90), width=2)
        draw.text((180, box_y1 + 25), "KEY HIGHLIGHTS & WORKFLOW FOCUS:", fill=(166, 227, 161), font=font_box_header)
        callout_y = box_y1 + 75
        for item in scene.callouts:
            draw.text((180, callout_y), f"•  {item}", fill=(249, 226, 175), font=font_box_content)
            callout_y += line_height

    # Footer
    draw.text((140, 940), "Egeria Project • Open Metadata & Governed Productivity • My Profile Cockpit", fill=(108, 112, 134), font=font_footer)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(output_png), "PNG")
    return output_png


class MediaProcessor:
    """Handles audio/video alignment, padding, title card creation, and multi-scene assembly."""

    def __init__(self, output_dir: Path):
        """Set up and create the audio, videos, narrated-videos and slides directories under output_dir."""
        self.output_dir = output_dir
        self.audio_dir = output_dir / "audio"
        self.videos_dir = output_dir / "videos"
        self.narrated_dir = output_dir / "videos_narrated"
        self.slides_dir = output_dir / "slides"

        for d in (self.audio_dir, self.videos_dir, self.narrated_dir, self.slides_dir):
            d.mkdir(parents=True, exist_ok=True)

    def get_duration(self, file_path: Path) -> float:
        """Get duration of audio or video file in seconds via ffprobe."""
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(file_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(res.stdout)
        return float(data["format"]["duration"])

    def create_title_slide_video(self, scene: SceneSpec, audio_path: Path, output_mp4: Path) -> Path:
        """Create a 1080p slide video clip with audio narration for camera/slide scenes."""
        audio_duration = self.get_duration(audio_path)
        total_duration = audio_duration + 1.0  # Add 1.0s grace pad

        png_path = self.slides_dir / f"slide_scene_{scene.number}.png"
        render_slide_image(scene, png_path)

        # Convert PNG + Audio to MP4 with consistent framerate, 48kHz stereo audio, no B-frames (QuickTime safety), and faststart
        cmd = [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-framerate",
            "25",
            "-i",
            str(png_path),
            "-i",
            str(audio_path),
            "-c:v",
            "libx264",
            "-r",
            "25",
            "-g",
            "50",
            "-keyint_min",
            "25",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-t",
            f"{total_duration:.2f}",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_mp4

    def merge_audio_video(
        self,
        video_path: Path,
        audio_path: Path,
        output_path: Path,
        lead_in_seconds: float = 0.5,
        lead_out_seconds: float = 1.0,
    ) -> Path:
        """Merge audio with a terminal video recording, dynamically matching duration with video freeze."""
        video_dur = self.get_duration(video_path)
        audio_dur = self.get_duration(audio_path)

        target_audio_dur = audio_dur + lead_in_seconds + lead_out_seconds

        print(f"  Merging: video={video_dur:.2f}s, audio={audio_dur:.2f}s -> target={target_audio_dur:.2f}s")

        # Audio filter: delay audio by lead_in, resample to 48kHz stereo, reset audio PTS
        adelay_ms = int(lead_in_seconds * 1000)
        audio_filter = f"[1:a]adelay={adelay_ms}|{adelay_ms},apad,aformat=sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS[a]"

        if target_audio_dur > video_dur:
            # Need to freeze last frame of video for (target_audio_dur - video_dur)
            diff = target_audio_dur - video_dur
            video_filter = (
                f"[0:v]fps=25,scale=1920:1080:force_original_aspect_ratio=decrease,"
                f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2,tpad=stop_mode=clone:stop_duration={diff:.2f},"
                f"setpts=PTS-STARTPTS[v]"
            )
            filter_complex = f"{video_filter};{audio_filter}"
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-i",
                str(audio_path),
                "-filter_complex",
                filter_complex,
                "-map",
                "[v]",
                "-map",
                "[a]",
                "-c:v",
                "libx264",
                "-r",
                "25",
                "-g",
                "50",
                "-keyint_min",
                "25",
                "-bf",
                "0",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-t",
                f"{target_audio_dur:.2f}",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
        else:
            # Video is longer than audio; audio will finish and padded silence will play until video end
            total_dur = video_dur
            video_filter = (
                f"[0:v]fps=25,scale=1920:1080:force_original_aspect_ratio=decrease,"
                f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setpts=PTS-STARTPTS[v]"
            )
            filter_complex = f"{video_filter};{audio_filter}"
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-i",
                str(audio_path),
                "-filter_complex",
                filter_complex,
                "-map",
                "[v]",
                "-map",
                "[a]",
                "-c:v",
                "libx264",
                "-r",
                "25",
                "-g",
                "50",
                "-keyint_min",
                "25",
                "-bf",
                "0",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-t",
                f"{total_dur:.2f}",
                "-movflags",
                "+faststart",
                str(output_path),
            ]

        subprocess.run(cmd, check=True, capture_output=True)
        return output_path

    def concatenate_audio_files(self, audio_paths: List[Path], output_path: Path, gap_seconds: float = 0.8) -> Path:
        """Concatenate multiple audio files with a brief silence gap between each."""
        filter_inputs = []
        filter_parts = []
        for i, ap in enumerate(audio_paths):
            filter_inputs.extend(["-i", str(ap)])
            # Pad each audio except the last with silence
            if i < len(audio_paths) - 1:
                filter_parts.append(f"[{i}:a]apad=pad_dur={gap_seconds:.2f}[a{i}];")
            else:
                filter_parts.append(f"[{i}:a]anull[a{i}];")

        concat_str = "".join(f"[a{i}]" for i in range(len(audio_paths)))
        filter_parts.append(f"{concat_str}concat=n={len(audio_paths)}:v=0:a=1[outa]")

        filter_complex = "".join(filter_parts)
        cmd = [
            "ffmpeg",
            "-y",
            *filter_inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            "[outa]",
            "-c:a",
            "libmp3lame",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-qscale:a",
            "2",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_path

    def concatenate_videos(self, video_paths: List[Path], output_path: Path) -> Path:
        """Concatenate a sequence of MP4 video files into a single master video."""
        filter_inputs = []
        filter_streams = []
        for i, vp in enumerate(video_paths):
            filter_inputs.extend(["-i", str(vp.resolve())])
            filter_streams.append(f"[{i}:v][{i}:a]")

        concat_spec = "".join(filter_streams) + f"concat=n={len(video_paths)}:v=1:a=1[outv][outa]"

        cmd = [
            "ffmpeg",
            "-y",
            *filter_inputs,
            "-filter_complex",
            concat_spec,
            "-map",
            "[outv]",
            "-map",
            "[outa]",
            "-c:v",
            "libx264",
            "-r",
            "25",
            "-g",
            "50",
            "-keyint_min",
            "25",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return output_path


async def generate_all_audio(
    synthesizer: VoiceoverSynthesizer,
    processor: MediaProcessor,
    target_scenes: Optional[List[int]] = None,
) -> Dict[int, Path]:
    """Generate audio MP3 files for all or selected scenes concurrently."""
    scenes_to_run = target_scenes if target_scenes is not None else list(SCENES.keys())
    audio_map: Dict[int, Path] = {}

    print(f"\n>>> Generating Voiceover Audio using [{synthesizer.backend.upper()}] voice: '{synthesizer.voice}'...", flush=True)

    async def synth_scene(num: int) -> tuple[int, Path]:
        """Synthesize one scene's dialogue to its MP3 file; returns (scene number, audio path)."""
        scene = SCENES[num]
        audio_file = processor.audio_dir / f"scene{num}_{slugify(scene.title)}.mp3"
        print(f"  [Synthesizing Scene {num}] {scene.title} ...", flush=True)
        await synthesizer.synthesize(scene.dialogue, audio_file)
        print(f"    ✓ Generated: {audio_file.name}", flush=True)
        return num, audio_file

    results = await asyncio.gather(*(synth_scene(num) for num in scenes_to_run))
    for num, audio_file in results:
        audio_map[num] = audio_file

    # Generate full episode audio (every scene, in order) via fast audio concatenation
    if all(k in audio_map for k in SCENES):
        full_audio = processor.audio_dir / "coco_pharma_my_profile_full_episode_audio.mp3"
        print(f"  [Assembling Full Episode Audio] Scenes 0 to {max(SCENES)} combined ...", flush=True)
        processor.concatenate_audio_files([audio_map[i] for i in sorted(SCENES)], full_audio, gap_seconds=1.2)
        print(f"    ✓ Generated: {full_audio.name}", flush=True)

    return audio_map


def build_narrated_videos(
    processor: MediaProcessor,
    audio_map: Dict[int, Path],
    target_scenes: Optional[List[int]] = None,
) -> List[Path]:
    """Assemble the individual narrated scene videos."""
    scenes_to_run = target_scenes if target_scenes is not None else list(SCENES.keys())
    narrated_clips: List[Path] = []

    print("\n>>> Merging Video Captures & Audio Narration with FFmpeg...", flush=True)

    for num in sorted(scenes_to_run):
        scene = SCENES[num]
        audio_path = audio_map.get(num)
        if not audio_path or not audio_path.exists():
            print(f"  [SKIP Scene {num}] Audio file missing.", flush=True)
            continue

        output_clip = processor.narrated_dir / f"scene{num}_{slugify(scene.title)}_narrated.mp4"

        if scene.scene_type in ("camera", "slide"):
            print(f"  [Building Slide Scene {num}] {scene.title} ...", flush=True)
            processor.create_title_slide_video(scene, audio_path, output_clip)
            narrated_clips.append(output_clip)
            print(f"    ✓ Rendered: {output_clip.name}", flush=True)
        else:
            # Terminal scene
            video_input = processor.videos_dir / (scene.video_file or f"scene{num}.mp4")
            if not video_input.exists():
                print(f"  [WARNING] Video recording missing for Scene {num}: {video_input.name}", flush=True)
                print("            Generating slide fallback for scene preview...", flush=True)
                processor.create_title_slide_video(scene, audio_path, output_clip)
            else:
                print(f"  [Merging Scene {num}] {scene.title} ...", flush=True)
                processor.merge_audio_video(video_input, audio_path, output_clip)
            narrated_clips.append(output_clip)
            print(f"    ✓ Rendered: {output_clip.name}", flush=True)

    return narrated_clips


def assemble_full_episode(processor: MediaProcessor, narrated_clips: List[Path]) -> Optional[Path]:
    """Concatenate every narrated scene, in scene order, into the complete video blog.

    Each terminal scene's recording starts on the app's main screen (the launch is hidden in the tape),
    so the scenes join without repeated launches. Scenes rendered on an earlier run are reused, so one
    scene can be re-recorded and the master rebuilt with --scene N --assemble.
    """
    print("\n>>> Assembling Master Complete Video Blog...")

    sequence = []
    for num in sorted(SCENES):
        clip = processor.narrated_dir / f"scene{num}_{slugify(SCENES[num].title)}_narrated.mp4"
        if clip.exists():
            sequence.append(clip)
        else:
            print(f"  [WARNING] Scene {num} has no narrated clip ({clip.name}); it is left out of the master.")
    if not sequence:
        sequence = narrated_clips

    master_output = processor.narrated_dir / "coco_pharma_my_profile_complete_video_blog.mp4"
    processor.concatenate_videos(sequence, master_output)
    print(f"  ✓ MASTER VIDEO CREATED: {master_output}")
    print(f"    Duration: {processor.get_duration(master_output):.1f} seconds")
    return master_output


async def main_async() -> None:
    """Parse the command line and run the voiceover pipeline: synthesize (or load) scene audio, build narrated videos, optionally assemble the full episode and export to the vault."""
    parser = argparse.ArgumentParser(description="Generate voiceover audio and assemble narrated videos for My Profile.")
    parser.add_argument(
        "--tts",
        choices=["auto", "edge", "say"],
        default="auto",
        help="TTS engine: 'edge' (Azure Neural) or 'say' (macOS native)",
    )
    parser.add_argument(
        "--voice",
        default=None,
        help=f"Voice name (default: {DEFAULT_EDGE_VOICE} for edge, {DEFAULT_SAY_VOICE} for say)",
    )
    parser.add_argument("--rate", default="+0%", help="Speech rate adjustment (e.g. '+5%%', '-5%%')")
    parser.add_argument(
        "--scene",
        default="all",
        help="Target scene number, 'terminal' (the recorded scenes only), or 'all' (default: all)",
    )
    parser.add_argument("--audio-only", action="store_true", help="Generate audio tracks without merging video")
    parser.add_argument("--merge-only", action="store_true", help="Merge existing audio without re-synthesizing")
    parser.add_argument("--assemble", action="store_true", help="Assemble complete master multi-scene video episode")
    parser.add_argument(
        "--export-vault",
        nargs="?",
        const="DEFAULT",
        default=None,
        help="Automatically sync generated videos to pdr-vault (optional custom vault path)",
    )
    parser.add_argument(
        "--all-assets",
        action="store_true",
        help="When exporting to vault, include all audio and slide assets alongside master videos",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Output directory path")

    args = parser.parse_args()

    processor = MediaProcessor(args.output_dir)
    synthesizer = VoiceoverSynthesizer(backend=args.tts, voice=args.voice, rate=args.rate)

    target_scenes: Optional[List[int]] = None
    if args.scene.isdigit():
        target_scenes = [int(args.scene)]
    elif args.scene.lower() == "terminal":
        target_scenes = [n for n, scene in SCENES.items() if scene.scene_type == "terminal"]
    elif args.scene.lower() == "all":
        target_scenes = list(SCENES.keys())

    print("========================================================================")
    print(" My Profile — Video Blog Voiceover & Video Assembly")
    print(" Series:  Coco Pharmaceuticals Data Governance Journey")
    print(" Persona: Callie Quartile (Data Scientist)")
    print(f" TTS:     {synthesizer.backend.upper()} (Voice: {synthesizer.voice})")
    print(f" Output:  {args.output_dir}")
    print("========================================================================")

    # 1. Generate Audio
    audio_map: Dict[int, Path] = {}
    if not args.merge_only:
        audio_map = await generate_all_audio(synthesizer, processor, target_scenes)
    else:
        # Load existing audio
        for num in (target_scenes or SCENES.keys()):
            scene = SCENES[num]
            f = processor.audio_dir / f"scene{num}_{slugify(scene.title)}.mp3"   # the name synth_scene writes
            if f.exists():
                audio_map[num] = f

    if args.audio_only:
        print("\n>>> Audio generation complete (--audio-only specified).")
        return

    # 2. Build Narrated Videos
    narrated_clips = build_narrated_videos(processor, audio_map, target_scenes)

    # 3. Assemble Full Episode if requested or if all scenes were built
    if args.assemble or (target_scenes is not None and len(target_scenes) == len(SCENES)):
        assemble_full_episode(processor, narrated_clips)

    print("\n========================================================================")
    print(" Pipeline completed successfully!")
    print(f" Narrated Videos: {processor.narrated_dir}")
    print(f" Audio Tracks:    {processor.audio_dir}")
    print("========================================================================")

    # Automated Vault Export Trigger
    should_export = args.export_vault is not None or os.getenv("PDR_VAULT_PATH") is not None
    if should_export and not args.audio_only:
        try:
            from export_vault import export_to_vault
            vault_custom = None if args.export_vault in (None, "DEFAULT") else args.export_vault
            print("\n[AUTO-EXPORT] Initiating automated synchronization to pdr-vault...")
            export_to_vault(vault_path=vault_custom, all_assets=args.all_assets)
        except Exception as e:
            print(f"[WARN] Failed to export to vault: {e}")


def main() -> None:
    """Command-line entry point; runs main_async()."""
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
