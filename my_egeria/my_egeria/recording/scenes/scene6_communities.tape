# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Working with Communities
# Narration: generate_voiceover.py scene "Working with Communities" (~43s); keep this tape about that long.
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
Sleep 3.44s
Tab
Sleep 165ms
Tab
Sleep 165ms
Sleep 410ms
Down
Sleep 673ms
Enter
Sleep 4.11s
Screenshot output/captures/scene6_communities.png
# "I'll join the observability special interest group as a contributor"
Sleep 405ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Sleep 210ms
Ctrl+U
Sleep 370ms
Type "Open Metadata"
Enter
Sleep 1.61s
Down
Sleep 1.18s
Ctrl+N
Sleep 2.39s
Screenshot output/captures/scene6_joined.png
# "Opening a community shows its latest blog posts, members, resources and comments"
Sleep 101ms
Shift+Tab
Sleep 45ms
Shift+Tab
Sleep 45ms
Shift+Tab
Sleep 45ms
Shift+Tab
Sleep 45ms
Shift+Tab
Sleep 45ms
Shift+Tab
Sleep 45ms
Down
Sleep 598ms
Enter
Sleep 6.85s
Tab
Sleep 1.38s
Screenshot output/captures/scene6_community.png
# "I can like Erin's post with Control L, and rate it with Control R"
Sleep 3.44s
Enter
Sleep 1.79s
Ctrl+L
Sleep 1.58s
Ctrl+R
Sleep 775ms
Tab
Type@35ms "Exactly what our oncology models need"
Sleep 694ms
Ctrl+S
# "And Control T creates a brand new community"
Sleep 1.48s
Screenshot output/captures/scene6_rated.png
Sleep 101ms
Escape
Sleep 471ms
Escape
Sleep 572ms
Ctrl+T
Sleep 4.92s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
