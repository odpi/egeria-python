# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Working with Projects
# Narration: generate_voiceover.py scene "Working with Projects" (~54s); keep this tape about that long.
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

# "Work with Projects lists the projects I belong to, and helps me find others to join"
Sleep 405ms
Tab
Sleep 165ms
Tab
Sleep 165ms
Down
Sleep 165ms
Down
Sleep 165ms
Down
Sleep 165ms
Sleep 417ms
Enter
Sleep 2.8s
Tab
# "This is the GHG calculators project, which I manage. It opens straight away"
Sleep 1.99s
Enter
Sleep 10.49s
Screenshot output/captures/scene7_project.png
# "Below are its blog, its team, its resources and its comments"
Sleep 4.66s
Tab
Sleep 65ms
Tab
Sleep 65ms
Sleep 711ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Sleep 814ms
Tab
Sleep 45ms
Tab
Sleep 45ms
Tab
Sleep 45ms
Tab
Sleep 45ms
Tab
Sleep 45ms
Tab
Sleep 45ms
Sleep 633ms
Tab
Sleep 65ms
Tab
Sleep 65ms
Tab
Sleep 65ms
# "Control L shows the linked projects ... I can follow the chain as far as it goes"
Sleep 4.36s
Ctrl+L
Sleep 3.2s
Down
Sleep 775ms
Down
Sleep 2.19s
Down
Sleep 315ms
Down
Sleep 315ms
Down
Sleep 315ms
Down
Sleep 315ms
Sleep 422ms
Up
Sleep 85ms
Up
Sleep 85ms
Up
Sleep 85ms
Up
Sleep 85ms
Sleep 431ms
Space
Sleep 1.28s
Down
Sleep 1.38s
Screenshot output/captures/scene7_linked.png
# "Control T creates a project ... with me as its leader"
Sleep 1.01s
Escape
Sleep 471ms
Escape
Sleep 876ms
Ctrl+T
Sleep 977ms
Type@40ms "Oncology Treatment Response Study"
Tab
Type@30ms "Model how patients respond to treatment"
Tab
Enter
Down
Sleep 85ms
Down
Sleep 85ms
Down
Sleep 85ms
Down
Sleep 85ms
Enter
Tab
Sleep 115ms
Tab
Sleep 115ms
Type@30ms "Build and validate the response model"
Sleep 1.75s
Ctrl+S
Sleep 3.41s
Screenshot output/captures/scene7_created.png
Sleep 405ms

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
