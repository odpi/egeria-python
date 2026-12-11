# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: The Main Screen
# Narration: generate_voiceover.py scene "The Main Screen" (~34s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene3_main_dashboard.tape
#
# Author: Peter Coldicott

Output output/videos/scene3_main_dashboard.mp4

Set Shell "bash"
Set FontSize 18
Set FontFamily "Menlo"
Set Width 1920
Set Height 1080
Set Padding 20
Set Theme "Catppuccin Mocha"
Set WindowBar "Colorful"
Set WindowBarSize 40
Set MarginFill "#1e1e2e"
Set BorderRadius 10
Set TypingSpeed 60ms

# Off camera: undo the last take's changes, launch as Callie and pass the splash screen
Hide
Type `cd "$(git rev-parse --show-toplevel)" && unset NO_COLOR && export COLORTERM=truecolor TERM=xterm-256color FORCE_COLOR=1 EGERIA_USER=calliequartile EGERIA_USER_PASSWORD=secret && .venv/bin/python my_egeria/my_egeria/recording/seed_demo_data.py --reset >/dev/null 2>&1; clear && uv run my_profile`
Enter
Sleep 16s
Enter
Sleep 7s
Show

# "This is my home screen ... communities, collections, and the menu"
Sleep 3s
Screenshot output/captures/scene3_main_screen.png
Tab
Sleep 1.5s
Tab
Sleep 1.5s
Down
Sleep 350ms
Down
Sleep 350ms
Down
Sleep 350ms
Down
Sleep 350ms
Sleep 500ms
# "Below are the roles ... and the teams"
Tab
Sleep 1.5s
Down
Sleep 500ms
Down
Sleep 500ms
Sleep 500ms
# "Pressing Enter on a team role opens My Team ... led by Tessa Tube"
Enter
Sleep 4.5s
Screenshot output/captures/scene3_my_team.png
Escape
Sleep 1s
# "On the right are my blog, my journal and my to-dos"
Tab
Sleep 800ms
Tab
Sleep 1.2s
Tab
Sleep 1.2s
Tab
Sleep 1.5s
# "at the bottom, my user identity and my projects"
Tab
Sleep 1.5s
Tab
Sleep 1.5s
# "The header shows my Karma Points"
Sleep 4s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
