# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Technology Types, Profile & Browser
# Narration: generate_voiceover.py scene "Technology Types, Profile & Browser" (~26s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene11_tech_types_profile.tape
#
# Author: Peter Coldicott

Output output/videos/scene11_tech_types_profile.mp4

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

# "Technology Types browses every kind of technology Egeria understands"
Sleep 607ms
Tab
Sleep 165ms
Tab
Sleep 165ms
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
Down
Sleep 45ms
Down
Sleep 45ms
Sleep 462ms
Enter
Sleep 1.79s
Tab
Sleep 572ms
Down
Sleep 365ms
Down
Sleep 365ms
Down
Sleep 365ms
Down
Sleep 365ms
# "Selecting one shows its catalog templates ... and the governance action processes"
Sleep 829ms
Enter
Sleep 6.85s
Screenshot output/captures/scene11_tech_type.png
# "Edit Profile keeps my own details up to date"
Sleep 1.82s
Escape
Sleep 370ms
Escape
Sleep 370ms
Down
Sleep 370ms
Enter
Sleep 4.01s
Screenshot output/captures/scene11_edit_profile.png
# "And My Profile also runs in a web browser, with serve my profile"
Sleep 5.36s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
