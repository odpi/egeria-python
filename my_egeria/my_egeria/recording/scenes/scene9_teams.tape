# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Working with Teams
# Narration: generate_voiceover.py scene "Working with Teams" (~46s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene9_teams.tape
#
# Author: Peter Coldicott

Output output/videos/scene9_teams.mp4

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

# "Here's the Clinical Trials Team, led by Tessa Tube, with its members, its roles, its blog and its comments"
Sleep 405ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Down
Sleep 65ms
Down
Sleep 65ms
Down
Sleep 65ms
Down
Sleep 65ms
Down
Sleep 65ms
Sleep 414ms
Enter
Sleep 1.79s
Enter
Sleep 1.79s
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
Down
Sleep 45ms
# "Tessa has posted that the week twelve results are in"
Sleep 3.65s
Tab
Sleep 215ms
Tab
Sleep 215ms
Tab
Sleep 215ms
Tab
Sleep 215ms
Tab
Sleep 215ms
Sleep 3.2s
Screenshot output/captures/scene9_team.png
# "Control L shows where the team sits, from the top of Coco Pharmaceuticals right down to us"
Sleep 3.24s
Ctrl+L
Sleep 4.82s
Up
Sleep 673ms
Up
Screenshot output/captures/scene9_hierarchy.png
# "I can find other teams and join them, or start one of my own"
Sleep 876ms
Escape
Sleep 572ms
Escape
# "Control T creates the Oncology Modelling Team, and I'm its leader"
Sleep 3.81s
Ctrl+T
Sleep 876ms
Type@40ms "Oncology Modelling Team"
Tab
Type@30ms "Builds the treatment response models"
Sleep 697ms
Ctrl+S
Sleep 1.79s
Down
Enter
# "So now I can add Peter Profile as a member"
Sleep 1.14s
Ctrl+N
Sleep 572ms
Type@40ms "Peter Pro"
Enter
Sleep 1.02s
Ctrl+S
# "give the team its own named roles, and choose which team it's part of: the Salk Lab Team"
Sleep 1.38s
Screenshot output/captures/scene9_members.png
Sleep 101ms
Ctrl+A
Sleep 1.48s
Escape
Sleep 370ms
Ctrl+L
Sleep 775ms
Ctrl+T
Sleep 572ms
Type "Salk"
Enter
Sleep 939ms
Ctrl+S
Sleep 2.9s
Screenshot output/captures/scene9_placed.png
Sleep 506ms

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
