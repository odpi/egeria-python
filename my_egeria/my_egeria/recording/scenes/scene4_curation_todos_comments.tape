# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Everyday Curation: To-Dos, Comments & Bookmarks
# Narration: generate_voiceover.py scene "Everyday Curation: To-Dos, Comments & Bookmarks" (~30s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene4_curation_todos_comments.tape
#
# Author: Peter Coldicott

Output output/videos/scene4_curation_todos_comments.mp4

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

# Go to the To-Dos table
Tab
Sleep 120ms
Tab
Sleep 120ms
Tab
Sleep 120ms
Tab
Sleep 120ms
Tab
Sleep 120ms
Tab
Sleep 120ms
Tab
Sleep 120ms
Sleep 1.5s
# "Control T opens the highlighted table for editing, and Control N adds a row"
Ctrl+T
Sleep 2s
Ctrl+N
Sleep 1.2s
Tab
Sleep 300ms
# "Here I'll add a to-do to book the patient cohort review"
Type "Book the patient cohort review"
Tab
Type@40ms "Agree the week 12 cohort with Tessa"
Tab
Type "1"
Sleep 400ms
Ctrl+S
Sleep 2s
Escape
Sleep 4s
Screenshot output/captures/scene4_todo_added.png
# "Control O shows the comments on any row, and Control N adds one"
Ctrl+O
Sleep 3s
Escape
Sleep 500ms
Ctrl+N
Sleep 1s
Tab
Type@40ms "Can Tessa join on Thursday?"
Tab
Type "Question"
Sleep 400ms
Ctrl+S
Sleep 2.5s
# "Control K bookmarks a row, and Control B opens my bookmarks"
Ctrl+K
Sleep 2s
Ctrl+B
Sleep 3.5s
Screenshot output/captures/scene4_bookmarks.png
Sleep 1s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
