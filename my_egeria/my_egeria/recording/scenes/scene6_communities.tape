# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Working with Communities
# Narration: generate_voiceover.py scene "Working with Communities" (~39s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene6_communities.tape
#
# Author: Peter Coldicott

Output output/videos/scene6_communities.mp4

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

# "Work with Communities lists the ones I belong to ... and helps me find others"
Tab
Sleep 200ms
Tab
Sleep 300ms
Down
Sleep 400ms
Enter
Sleep 6s
Screenshot output/captures/scene6_communities.png
# "I'll join the observability special interest group as a contributor"
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Tab
Sleep 100ms
Ctrl+U
Type "Open Metadata"
Enter
Sleep 3s
Down
Sleep 800ms
Ctrl+N
Sleep 3.5s
Screenshot output/captures/scene6_joined.png
# "Opening a community shows its latest blog posts, members, resources and comments"
Shift+Tab
Sleep 100ms
Shift+Tab
Sleep 100ms
Shift+Tab
Sleep 100ms
Shift+Tab
Sleep 100ms
Shift+Tab
Sleep 100ms
Shift+Tab
Sleep 600ms
Down
Sleep 600ms
Enter
Sleep 7s
Screenshot output/captures/scene6_community.png
# "I can like Erin's post with Control L, and rate it with Control R"
Tab
Sleep 500ms
Enter
Sleep 3s
Ctrl+L
Sleep 2.5s
Ctrl+R
Sleep 1.5s
Tab
Type@40ms "Exactly what our oncology models need"
Sleep 500ms
Ctrl+S
Sleep 3s
Screenshot output/captures/scene6_rated.png
# "And Control T creates a brand new community"
Escape
Sleep 1s
Escape
Sleep 1s
Ctrl+T
Sleep 3.5s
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
