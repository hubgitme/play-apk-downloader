#!/usr/bin/env bash
# Merge split APKs (App Bundle) into ONE installable APK and re-sign it.
#
# Usage:  scripts/merge_and_sign.sh <splits-dir> <output.apk>
#
# - Downloads APKEditor 1.4.9 (pinned) if not present in tools/
# - java -jar APKEditor.jar m -i <dir> -o merged.apk
# - Re-signs with apksigner (Android build-tools 34, from $ANDROID_HOME)
#   using a throwaway debug keystore generated on the runner.
#
# WARNING: merging strips the original Play signature. The merged APK is
# re-signed with a debug key, so it CANNOT be updated from Google Play on
# top of a Play-installed copy, and for Meta / banking apps it is safer
# to install the original splits instead (adb install-multiple / SAI).
# The workflow only calls this when Play returned >1 APK; a single APK
# from APKPure keeps its original signature and never goes through here.
set -euo pipefail

INPUT_DIR="${1:?usage: merge_and_sign.sh <splits-dir> <output.apk>}"
OUTPUT_APK="${2:?usage: merge_and_sign.sh <splits-dir> <output.apk>}"
APKEDITOR_VERSION="1.4.9"
TOOLS_DIR="${TOOLS_DIR:-tools}"
APKEDITOR_JAR="$TOOLS_DIR/APKEditor-$APKEDITOR_VERSION.jar"

mkdir -p "$TOOLS_DIR"
if [ ! -f "$APKEDITOR_JAR" ]; then
  echo "Downloading APKEditor $APKEDITOR_VERSION ..."
  curl -sSL -o "$APKEDITOR_JAR" \
    "https://github.com/REAndroid/APKEditor/releases/download/V$APKEDITOR_VERSION/APKEditor-$APKEDITOR_VERSION.jar"
fi

echo "Merging splits in $INPUT_DIR ..."
java -jar "$APKEDITOR_JAR" m -i "$INPUT_DIR" -o merged-unsigned.apk

# Find apksigner (build-tools 34 preferred, PATH fallback)
APKSIGNER=""
for cand in \
  "${ANDROID_HOME:-}/build-tools/34.0.0/apksigner" \
  "${ANDROID_SDK_ROOT:-}/build-tools/34.0.0/apksigner" \
  "$(command -v apksigner || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ]; then APKSIGNER="$cand"; break; fi
done
if [ -z "$APKSIGNER" ]; then
  echo "ERROR: apksigner not found. Install Android build-tools 34.0.0." >&2
  exit 1
fi

# Throwaway debug keystore (runner-local only, never committed)
KEYSTORE="${DEBUG_KEYSTORE:-debug.keystore}"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass android \
    -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 \
    -validity 10000 -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi

echo "Re-signing merged APK (debug key) ..."
"$APKSIGNER" sign --ks "$KEYSTORE" --ks-pass pass:android \
  --key-pass pass:android --ks-key-alias androiddebugkey \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --out "$OUTPUT_APK" merged-unsigned.apk

echo "Verifying merged APK ..."
"$APKSIGNER" verify --verbose "$OUTPUT_APK"
rm -f merged-unsigned.apk
echo "MERGED: $OUTPUT_APK"
