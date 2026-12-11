# SPDX-License-Identifier: Apache-2.0
# Copyright Contributors to the ODPi Egeria project.
#
# VHS tape: Launch, Reconnect & Change User
# Narration: generate_voiceover.py scene "Launch, Reconnect & Change User" (~29s); keep this tape about that long.
# Run from the recording folder (run_recordings.sh does): vhs scenes/scene2_launch_and_startup.tape
#
# Author: Peter Coldicott

Output output/videos/scene2_launch_and_startup.mp4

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

# Off camera: wrap uv so that the on-camera "uv run my_profile" also starts a proxy on port 9999 that
# refuses connections for 10s and then forwards to Egeria on 9443; the app starts while "Egeria
# isn't running" and its own ten-second retry succeeds
Hide
Type `cd "$(git rev-parse --show-toplevel)" && unset NO_COLOR && export COLORTERM=truecolor TERM=xterm-256color FORCE_COLOR=1 EGERIA_USER=calliequartile EGERIA_USER_PASSWORD=secret EGERIA_PLATFORM_URL=https://localhost:9999 && .venv/bin/python my_egeria/my_egeria/recording/seed_demo_data.py --reset >/dev/null 2>&1; pkill -f delayed_proxy.py; uv() { (.venv/bin/python my_egeria/my_egeria/recording/delayed_proxy.py 9999 9443 10 90 >/dev/null 2>&1 &); command uv "$@"; }; clear`
Enter
Sleep 12s
Show
Sleep 500ms
Type "uv run my_profile"
Sleep 300ms
Enter
# "When I start My Profile, I'm greeted by name while my profile loads in the background"
Sleep 4s
Screenshot output/captures/scene2_splash.png
Enter
# "If Egeria isn't running yet ... tries again every ten seconds"
Sleep 3s
Screenshot output/captures/scene2_connection_error.png
Sleep 9s
# "Once Egeria answers, my profile appears"
Screenshot output/captures/scene2_profile_loaded.png
Sleep 3s
# "Change User lets a colleague sign in ..."
Tab
Sleep 200ms
Tab
Sleep 300ms
Up
Sleep 700ms
Enter
Sleep 3s
Screenshot output/captures/scene2_change_user.png
Sleep 2s
# "I'll stay as myself and continue."
Escape
Sleep 2s

# Off camera: quit
Hide
Escape
Escape
Escape
Sleep 1s
Type "q"
Sleep 2s
