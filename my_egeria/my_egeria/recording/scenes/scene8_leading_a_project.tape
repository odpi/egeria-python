# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Leading a Project
# Narration: generate_voiceover.py scene "Leading a Project" (~46s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene8_leading_a_project.tape
#
# Author: Peter Coldicott

Output output/videos/scene8_leading_a_project.mp4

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

# Off camera: undo the last take's changes and create the study project, launch as Callie and pass the splash screen
Hide
Type `cd "$(git rev-parse --show-toplevel)" && unset NO_COLOR && export COLORTERM=truecolor TERM=xterm-256color FORCE_COLOR=1 EGERIA_USER=calliequartile EGERIA_USER_PASSWORD=secret && .venv/bin/python my_egeria/my_egeria/recording/seed_demo_data.py --study-project >/dev/null 2>&1; clear && uv run my_profile`
Enter
Sleep 16s
Enter
Sleep 7s
Show

# "Because I lead this study, I can run it from right here"
Sleep 304ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Down
Sleep 85ms
Down
Sleep 85ms
Down
Sleep 85ms
Sleep 251ms
Enter
Sleep 1.38s
Tab
Down
Sleep 537ms
Enter
# "Control E records progress. I'll make it active, say it's on track, switch on started today, and add a note"
Sleep 1.58s
Ctrl+E
Sleep 1.38s
Shift+Tab
Shift+Tab
Shift+Tab
Shift+Tab
Shift+Tab
Enter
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
Enter
Sleep 1.38s
Tab
Sleep 65ms
Tab
Sleep 65ms
Enter
Down
Sleep 115ms
Down
Sleep 115ms
Enter
Sleep 1.05s
Tab
Enter
Tab
Sleep 65ms
Tab
Sleep 65ms
Type@35ms "Cohort agreed with Tessa. Modelling starts today."
Sleep 849ms
Screenshot output/captures/scene8_progress.png
Sleep 202ms
Ctrl+S
# "The details change, and the same update is posted to the project's blog"
Sleep 4.62s
Screenshot output/captures/scene8_recorded.png
# "With the members list selected, Control N adds someone to the team"
Sleep 1.92s
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Sleep 1.63s
Ctrl+N
Sleep 2.7s
Type "Tessa"
Enter
Sleep 1.89s
Ctrl+S
# "Control A opens the project's roles, where I can define a role, like model reviewer"
Sleep 2.19s
Ctrl+A
Sleep 1.99s
Ctrl+N
Sleep 977ms
Type@50ms "Model Reviewer"
Tab
Type@30ms "Checks the response model before each release"
Sleep 647ms
Ctrl+S
Sleep 1.69s
Screenshot output/captures/scene8_roles.png
# "And Control T edits any of the details"
Sleep 101ms
Escape
Sleep 572ms
Ctrl+T
Sleep 2.09s
Screenshot output/captures/scene8_edit.png
Sleep 1.42s
Escape
Sleep 5.03s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
