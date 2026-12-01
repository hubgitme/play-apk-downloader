#!/usr/bin/env bash
# Download an app from Google Play with gplaydl 2.1.0 (anonymous token).
# Usage: play_download.sh <package> <arch> <outdir> [version_code]
# Exits 0 only if at least one .apk landed in <outdir>.
#
# The anonymous token comes from the Aurora Store dispenser, whose shared
# pool is FLAKY on GitHub runner IPs: it rejects every profile for a
# while, then works minutes later. Two facts make retries work:
#  * every auth attempt draws a DIFFERENT device profile from the pool;
#  * the token is NOT tied to the profile arch (proven: a token from an
#    armv7-profile auth downloads arm64 APKs), so attempts alternate
#    arm64/armv7 profiles to draw from both pools.
# Hence 8 attempts, 45s apart, with the token cache cleared before
# attempts 1 and 5. If all 8 fail, the step fails with a clear message
# and the workflow falls through to the mirrors.
set -u

PACKAGE="$1"
ARCH="$2"
OUTDIR="$3"
VERSION_CODE="${4:-}"

mkdir -p "$OUTDIR"
AUTH_OK=0
for i in 1 2 3 4 5 6 7 8; do
  if [ "$i" = 1 ] || [ "$i" = 5 ]; then
    gplaydl auth --clear >/dev/null 2>&1 || true
  fi
  if [ $((i % 2)) = 1 ]; then TRY_ARCH="arm64"; else TRY_ARCH="armv7"; fi
  echo "Auth attempt $i/8 (device profile: $TRY_ARCH)..."
  if gplaydl auth --arch "$TRY_ARCH"; then
    AUTH_OK=1
    break
  fi
  sleep 45
done
if [ "$AUTH_OK" != 1 ]; then
  echo "PLAY RESULT: auth failed — the Aurora dispenser rejected all 8 attempts (arm64 + armv7 profiles). Try again later; the pool recovers over time."
  exit 1
fi

# NOTE: gplaydl 2.1.0 has NO --no-extras flag (passing it fails the
# download with "No such option"). Splits are wanted — the pick step
# merges them — and OBB is opt-in, so a plain download is correct.
ARGS=(download "$PACKAGE" -a "$ARCH" -o "$OUTDIR")
if [ -n "$VERSION_CODE" ]; then
  ARGS+=(-v "$VERSION_CODE")
fi
if ! gplaydl "${ARGS[@]}"; then
  echo "PLAY RESULT: download command failed for $PACKAGE (arch $ARCH)."
  exit 1
fi
COUNT="$(ls "$OUTDIR"/*.apk 2>/dev/null | wc -l | tr -d ' ')"
echo "PLAY RESULT: downloaded $COUNT APK file(s) into $OUTDIR."
if [ "$COUNT" -ge 1 ]; then
  exit 0
else
  echo "PLAY RESULT: download ran but produced no .apk files."
  exit 1
fi
