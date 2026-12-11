# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: My Network & Feedback
# Narration: generate_voiceover.py scene "My Network & Feedback" (~26s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene8_network_feedback.tape
#
# Author: Peter Coldicott

Output output/videos/scene8_network_feedback.mp4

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

# "My Network is the people I work with most. Control O shows a colleague's details"
Tab
Sleep 200ms
Tab
Sleep 300ms
Enter
Sleep 4s
Tab
Sleep 300ms
Down
Sleep 400ms
Ctrl+O
Sleep 3s
Screenshot output/captures/scene8_network.png
# "To add someone, I search by name, choose them, and add a nickname and a note"
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Type "Faith"
Enter
Sleep 2.5s
Enter
Sleep 500ms
Type "Faith"
Tab
Type@35ms "Privacy officer for our clinical trial data"
Tab
Sleep 300ms
Enter
Sleep 3s
Screenshot output/captures/scene8_peer_added.png
# "Control F leaves feedback from any screen"
Ctrl+F
Sleep 4s
Screenshot output/captures/scene8_feedback.png
Escape
Sleep 1s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
