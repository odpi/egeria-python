# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: My Network & Feedback
# Narration: generate_voiceover.py scene "My Network & Feedback" (~28s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene10_network_feedback.tape
#
# Author: Peter Coldicott

Output output/videos/scene10_network_feedback.mp4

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
Sleep 506ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Sleep 410ms
Enter
Sleep 1.48s
Tab
Sleep 572ms
Down
Sleep 977ms
Ctrl+O
Sleep 3.81s
Screenshot output/captures/scene10_network.png
# "To add someone, I search by name, choose them, and add a nickname and a note"
Sleep 202ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Sleep 410ms
Type "Faith"
Enter
Sleep 1.89s
Enter
Sleep 471ms
Type "Faith"
Tab
Type@35ms "Privacy officer for our clinical trial data"
Tab
Sleep 1.46s
Enter
Sleep 4.32s
Screenshot output/captures/scene10_peer_added.png
# "Control F leaves feedback from any screen"
Sleep 1.92s
Ctrl+F
Sleep 1.18s
Type@50ms "The new project and team screens are a joy to use"
Sleep 1.4s
Screenshot output/captures/scene10_feedback.png
Sleep 1.62s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
