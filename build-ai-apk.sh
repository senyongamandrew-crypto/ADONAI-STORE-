#!/usr/bin/env bash
# Adonai AI Team — Android APK build (real Gradle compile + signing)
set -euo pipefail

echo "Adonai AI Team Android APK build"
echo "Requires: JDK 17 + Android SDK (ANDROID_HOME) + Gradle"

node scripts/build-ai-apk.js "$@"

echo "Done. Install with: adb install -r dist/adonai-ai-team.apk"
