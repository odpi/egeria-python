# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Working with Projects
# Narration: generate_voiceover.py scene "Working with Projects" (~34s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene7_projects.tape
#
# Author: Peter Coldicott

Output output/videos/scene7_projects.mp4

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

# "Work with Projects shows the projects I'm involved in, like the GHG calculators"
Tab
Sleep 200ms
Tab
Sleep 300ms
Down
Sleep 250ms
Down
Sleep 250ms
Down
Sleep 250ms
Enter
Sleep 6s
# "Opening one shows its team, its blog and notes, its resources and dependencies, and its comments"
Tab
Sleep 500ms
Enter
Sleep 9s
Screenshot output/captures/scene7_project.png
Escape
Sleep 1s
# "Control T creates a project ... a study project ... with me as leader"
Ctrl+T
Sleep 1s
Type@40ms "Oncology Treatment Response Study"
Tab
Type@40ms "Model how patients respond to treatment"
Tab
Enter
Sleep 400ms
Down
Sleep 250ms
Down
Sleep 250ms
Down
Sleep 250ms
Down
Sleep 250ms
Enter
Sleep 300ms
Tab
Sleep 200ms
Tab
Type@40ms "Build and validate the response model"
Sleep 600ms
Ctrl+S
Sleep 4s
Screenshot output/captures/scene7_created.png
# "Find Project helps me discover and join projects across the company"
Sleep 3s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
