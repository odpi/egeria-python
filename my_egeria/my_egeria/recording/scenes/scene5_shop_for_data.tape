# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Shop for Data & Subscriptions
# Narration: generate_voiceover.py scene "Shop for Data & Subscriptions" (~35s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene5_shop_for_data.tape
#
# Author: Peter Coldicott

Output output/videos/scene5_shop_for_data.mp4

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

# "When I need data, I go shopping. Catalogs and Shop for Data ..."
Tab
Sleep 200ms
Tab
Sleep 300ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Down
Sleep 120ms
Sleep 400ms
Enter
Sleep 9s
Screenshot output/captures/scene5_shop.png
# "Control G searches the glossary terms; let's look for patient"
Ctrl+G
Sleep 1s
Tab
Type "patient"
Enter
Sleep 4s
Screenshot output/captures/scene5_glossary_search.png
Escape
Sleep 1s
# "Control U opens a subscription request ..."
Tab
Sleep 200ms
Tab
Sleep 200ms
Tab
Sleep 1s
Ctrl+U
Sleep 1.5s
Tab
Ctrl+U
Type@40ms "Clinical trial data products"
Tab
Type@40ms "Trial data for the oncology model"
Tab
Type "SUB-ONC-1"
Sleep 800ms
Ctrl+S
Sleep 2.5s
# "And my subscriptions are listed under Subscriptions in the menu"
Up
Sleep 600ms
Enter
Sleep 5s
Screenshot output/captures/scene5_subscriptions.png
Sleep 2s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
