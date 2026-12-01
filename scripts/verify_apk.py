#!/usr/bin/env python3
"""Verify a downloaded APK is the right app, for the right ABI, and signed.

Checks (all must pass, otherwise exit != 0):
  * file exists, non-empty, valid ZIP (zip test)
  * manifest package == expected package
  * native libs: the requested ABI is preferred, but an APK whose only
    native code is armeabi-v7a is still accepted for an arm64 request
    (it installs on arm64 phones in 32-bit mode) — it is labelled with
    its real ABI instead of failing. Code that cannot run on the target
    at all (x86 libs for ARM, arm64-only libs for a 32-bit request)
    still fails.
  * APK Signature Scheme v2 or v3 present (androguard)
  * `apksigner verify` passes, when apksigner is available

Writes a manifest.json with package, version, size, sha256, signer and ABIs.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

ABI_BY_ARCH = {
    "arm64": "arm64-v8a",
    "armv7": "armeabi-v7a",
    "x86_64": "x86_64",
}


def resolve_abi(expected_abi: str, abis: list[str]) -> tuple[str, str | None, str | None]:
    """Pick the ABI the artifact actually has.

    Returns (actual_abi, warning, error). The run must NOT fail just
    because the app ships no build for the requested ABI: a 64-bit
    phone runs 32-bit ARM code, so an armeabi-v7a-only APK is still
    installable on arm64 — but it is NOT an arm64 build, so it is
    labelled with its real ABI instead of failing (MahsaNet is such
    an app). Anything that cannot run on the target at all (x86 code
    for an ARM phone, arm64-only code for a 32-bit phone) still fails.
    """
    if expected_abi in abis:
        return expected_abi, None, None
    if not abis:
        return expected_abi, "APK has no native libs (pure Java/Kotlin); ABI check skipped", None
    if expected_abi == "arm64-v8a" and "armeabi-v7a" in abis:
        return "armeabi-v7a", (
            "APK has no arm64 build; it contains only armeabi-v7a native libs "
            "(installs on arm64 phones in 32-bit mode)"), None
    return expected_abi, None, (
        f"expected ABI {expected_abi} not in APK; found libs: {abis} — "
        "no build for this ABI exists")


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apk", required=True)
    ap.add_argument("--package", required=True)
    ap.add_argument("--arch", required=True, choices=list(ABI_BY_ARCH))
    ap.add_argument("--out", default="manifest.json")
    args = ap.parse_args()

    expected_abi = ABI_BY_ARCH[args.arch]
    errors: list[str] = []
    warnings: list[str] = []

    if not os.path.isfile(args.apk):
        print(f"ERROR: APK not found: {args.apk}", file=sys.stderr)
        return 2
    size = os.path.getsize(args.apk)
    if size == 0:
        print("ERROR: APK is empty", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.apk) as z:
        bad = z.testzip()
        if bad is not None:
            errors.append(f"corrupt ZIP entry: {bad}")
        names = z.namelist()
        abis = sorted({n.split("/")[1] for n in names
                       if n.startswith("lib/") and len(n.split("/")) > 2})
    actual_abi, abi_warning, abi_error = resolve_abi(expected_abi, abis)
    if abi_warning:
        warnings.append(abi_warning)
    if abi_error:
        errors.append(abi_error)
    if len(abis) > 1:
        warnings.append(f"APK contains several ABIs: {abis}")

    try:
        from loguru import logger as _loguru_logger  # androguard is very chatty
        _loguru_logger.remove()
    except Exception:
        pass
    try:
        from androguard.core.apk import APK  # type: ignore
    except ImportError:
        print("ERROR: androguard not installed (pip install androguard)", file=sys.stderr)
        return 2

    import logging
    logging.disable(logging.CRITICAL)
    a = APK(args.apk)
    pkg = a.get_package()
    version_name = a.get_androidversion_name()
    version_code = a.get_androidversion_code()
    if pkg != args.package:
        errors.append(f"package mismatch: APK is {pkg}, expected {args.package}")
    signed_v2 = bool(a.is_signed_v2())
    signed_v3 = bool(a.is_signed_v3())
    if not (signed_v2 or signed_v3):
        errors.append("APK has no v2/v3 signature")

    signer = ""
    signer_sha256 = ""
    try:
        for cert in a.get_certificates():
            signer = cert.subject.human_friendly
            signer_sha256 = cert.sha256_fingerprint
            break
    except Exception:
        pass

    apksigner = shutil.which("apksigner")
    apksigner_ok = None
    if apksigner:
        r = subprocess.run([apksigner, "verify", "--verbose", args.apk],
                           capture_output=True, text=True)
        apksigner_ok = ("Verifies" in r.stdout) or (r.returncode == 0 and "DOES NOT VERIFY" not in r.stdout)
        if not apksigner_ok:
            errors.append(f"apksigner verify failed:\n{r.stdout}\n{r.stderr}")
    else:
        warnings.append("apksigner not in PATH, signature checked only via androguard")

    manifest = {
        "package": pkg,
        "expected_package": args.package,
        "version_name": version_name,
        "version_code": version_code,
        "min_sdk": a.get_min_sdk_version(),
        "target_sdk": a.get_target_sdk_version(),
        "arch": args.arch,
        "abi": actual_abi,
        "abi_requested": expected_abi,
        "abis_in_apk": abis,
        "size_bytes": size,
        "sha256": sha256_of(args.apk),
        "signed_v2": signed_v2,
        "signed_v3": signed_v3,
        "apksigner_verify": apksigner_ok,
        "signer": signer,
        "signer_sha256": signer_sha256,
        "warnings": warnings,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"package:      {pkg}  (expected {args.package})")
    print(f"version:      {version_name}  (code {version_code})")
    print(f"min/target:   {manifest['min_sdk']} / {manifest['target_sdk']}")
    print(f"ABIs in APK:  {abis}  (requested {expected_abi}, artifact ABI {actual_abi})")
    print(f"size:         {size / 1024 / 1024:.1f} MB")
    print(f"sha256:       {manifest['sha256']}")
    print(f"signed v2/v3: {signed_v2} / {signed_v3}   apksigner: {apksigner_ok}")
    print(f"signer:       {signer}")
    if signer_sha256:
        print(f"signer SHA-256: {signer_sha256}")
    for w in warnings:
        print(f"WARNING: {w}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print("VERIFY: OK — APK is healthy for this package + ABI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
