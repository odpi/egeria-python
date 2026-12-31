# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Shop for Data & Subscriptions
# Narration: generate_voiceover.py scene "Shop for Data & Subscriptions" (~43s); keep this tape about that long.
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
Sleep 607ms
Tab
Sleep 165ms
Tab
Sleep 165ms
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
Down
Sleep 65ms
Sleep 929ms
Enter
Sleep 10.09s
Screenshot output/captures/scene5_shop.png
# "Pressing Enter on any of them explores what's inside"
Sleep 1.62s
Tab
Sleep 775ms
Down
Sleep 673ms
Down
Sleep 673ms
Down
# "Control G searches the glossary terms; let's look for hospital"
Sleep 2.39s
Ctrl+G
Sleep 977ms
Tab
Sleep 1.38s
Type "hospital"
Sleep 330ms
Enter
Sleep 2.19s
Screenshot output/captures/scene5_glossary_search.png
Sleep 405ms
Escape
# "Control U opens a subscription request ..."
Sleep 471ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Sleep 663ms
Ctrl+U
Sleep 572ms
Tab
Sleep 370ms
Ctrl+U
Sleep 370ms
Type@45ms "Clinical trial data products"
Tab
Type@45ms "Trial data for the oncology model"
Tab
Type "SUB-ONC-1"
Sleep 3.22s
Ctrl+S
# "And my subscriptions are listed under Subscriptions in the menu"
Sleep 3.51s
Up
Sleep 775ms
Enter
Sleep 3.2s
Screenshot output/captures/scene5_subscriptions.png
Sleep 810ms

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
