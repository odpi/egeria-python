# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Shop for Data & Subscriptions
# Narration: generate_voiceover.py scene "Shop for Data & Subscriptions" (~50s); keep this tape about that long.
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
Sleep 8.57s
Screenshot output/captures/scene5_shop.png
# "Pressing Enter on a catalog shows what's inside it: families of products, and the products in each"
Sleep 708ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Tab
Sleep 115ms
Sleep 562ms
Down
Sleep 977ms
Enter
Sleep 1.99s
Down
Sleep 977ms
Enter
Sleep 1.79s
Down
Sleep 215ms
Down
Sleep 215ms
Down
Sleep 215ms
Down
Sleep 215ms
Down
Sleep 215ms
Down
Sleep 215ms
# "Here's the list of our locations ... and the first rows of its data"
Sleep 7.61s
Screenshot output/captures/scene5_product.png
# "Control U subscribes to it, and Egeria links the subscription to the product, and to me"
Sleep 4.05s
Ctrl+U
Sleep 876ms
Tab
Sleep 269ms
Ctrl+U
Sleep 370ms
Type@45ms "Trial site locations"
Tab
Type@40ms "Where our trial sites are"
Tab
Type "SUB-ONC-1"
Sleep 728ms
Ctrl+S
# "Back in the shop, Control G searches the glossary terms; let's look for hospital"
Sleep 1.58s
Escape
Sleep 1.18s
Ctrl+G
Sleep 1.18s
Tab
Sleep 1.28s
Type "hospital"
Enter
Sleep 2.02s
Screenshot output/captures/scene5_glossary_search.png
# "And my subscriptions are always listed under Subscriptions in the menu"
Sleep 202ms
Escape
Sleep 775ms
Escape
Sleep 572ms
Up
Sleep 471ms
Enter
Sleep 2.9s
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
