# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Everyday Curation: To-Dos, Comments & Bookmarks
# Narration: generate_voiceover.py scene "Everyday Curation: To-Dos, Comments & Bookmarks" (~34s); keep this tape about that long.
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
Sleep 1.01s
Tab
Sleep 165ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Tab
Sleep 165ms
# "Control T opens the highlighted table for editing, and Control N adds a row"
Sleep 2.45s
Ctrl+T
Sleep 2.6s
Ctrl+N
# "Here I'll add a to-do to book the patient cohort review"
Sleep 977ms
Tab
Type@38ms "Book the patient cohort review"
Tab
Type@22ms "Agree the week 12 cohort with Tessa"
Tab
Type "1"
Sleep 860ms
Ctrl+S
# "and back on the main screen it's already there"
Sleep 977ms
Escape
Sleep 4.32s
Screenshot output/captures/scene4_todo_added.png
# "Control O shows the comments on any row, and Control N adds one"
Sleep 607ms
Ctrl+O
Sleep 2.09s
Escape
Sleep 471ms
Ctrl+N
Sleep 775ms
Tab
Type@35ms "Can Tessa join on Thursday?"
Tab
Type "Question"
Sleep 1.34s
Ctrl+S
# "Control K bookmarks a row, and Control B opens my bookmarks"
Sleep 2.19s
Ctrl+K
Sleep 1.99s
Ctrl+B
Sleep 3.91s
Screenshot output/captures/scene4_bookmarks.png
Sleep 2.02s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
