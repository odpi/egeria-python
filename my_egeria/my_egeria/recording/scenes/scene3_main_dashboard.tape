# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: The Main Screen & Getting Around
# Narration: generate_voiceover.py scene "The Main Screen & Getting Around" (~50s); keep this tape about that long.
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

# "Along the top are my communities, my collections, and the menu"
Sleep 7.39s
Tab
Sleep 1.48s
Tab
Sleep 775ms
Down
Sleep 265ms
Down
Sleep 265ms
Down
Sleep 265ms
Down
Sleep 265ms
# "Below are my roles and my teams, then my blog, my journal and my to-dos"
Sleep 1.63s
Tab
Sleep 977ms
Tab
Sleep 977ms
Tab
Sleep 876ms
Tab
Sleep 775ms
Tab
# "at the bottom, my user identity and my projects"
Sleep 1.89s
Tab
Sleep 1.58s
Tab
Screenshot output/captures/scene3_main_screen.png
# "Tab moves from panel to panel, and the arrow keys move within one"
Sleep 3.2s
Shift+Tab
Sleep 315ms
Shift+Tab
Sleep 315ms
Shift+Tab
Sleep 315ms
Shift+Tab
Sleep 315ms
Shift+Tab
Sleep 315ms
Shift+Tab
Sleep 315ms
Sleep 1.14s
Down
Sleep 876ms
Down
# "Enter opens whatever is highlighted ... the team behind one of my roles"
Sleep 2.09s
Enter
Sleep 4.52s
Screenshot output/captures/scene3_team.png
Sleep 101ms
Ctrl+L
# "Escape takes me back a step, and Q brings me straight home"
Sleep 2.8s
Escape
Sleep 2.5s
Type "q"
# "The keys I can use are always listed along the bottom ... Karma Points"
Sleep 11.68s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
