"""Pin a delivered runtime version in release.json after reading it back from production.

    python3 -I -B scripts/sync_pin.py 0.2.0

The release operator delivers immutable assets to
https://orkmeter.com/releases/opencode/<version>/. This script fetches
that version's manifest.json and every runtime binary it lists, checks each
binary's size and SHA-256 against the manifest, and only then writes
release.json. It needs no credential and follows no redirect.
"""
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

BASE = "https://orkmeter.com/releases/opencode/"
CLIENT = "opencode"
# Every release carries a runtime for each of these; more may be added.
REQUIRED = ("darwin-amd64", "darwin-arm64", "linux-amd64", "linux-arm64", "windows-amd64")
VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
ASSET = re.compile(r"ork-meter-opencode-runtime-((darwin|linux)-(amd64|arm64)|(windows)-(amd64|arm64)\.exe)")
DIGEST = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
MAX_MANIFEST = 64 * 1024
MAX_ASSET = 128 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, limit):
    with build_opener(NoRedirect).open(url, timeout=60) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise SystemExit(f"{url} is larger than {limit} bytes")
    return body


def number(version):
    return tuple(int(part) for part in version.split("."))


def platform(name):
    return name.removeprefix("ork-meter-opencode-runtime-").removesuffix(".exe")


def pin(version, current=None, fetch=fetch):
    """Return the release.json content for a delivered version, or stop with the reason."""
    if not VERSION.fullmatch(version):
        raise SystemExit("Expected a version such as 0.2.0")
    if current is not None and number(current["version"]) >= number(version):
        raise SystemExit(f"release.json already pins {current['version']}; a new pin must advance the version")
    root = BASE + version + "/"
    manifest = json.loads(fetch(root + "manifest.json", MAX_MANIFEST))
    if not isinstance(manifest, dict):
        raise SystemExit("manifest.json is not an object")
    if (manifest.get("schema"), manifest.get("version"), manifest.get("tag")) != (1, version, "v" + version):
        raise SystemExit("manifest.json does not describe this version")
    commit = manifest.get("commit")
    if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        raise SystemExit("manifest.json has no source commit")
    listed = manifest.get("assets")
    if not isinstance(listed, list) or not listed:
        raise SystemExit("manifest.json lists no assets")
    assets = {}
    for asset in listed:
        if not isinstance(asset, dict):
            raise SystemExit("manifest.json has a malformed asset")
        name, digest, size = asset.get("file"), asset.get("sha256"), asset.get("size")
        if (asset.get("client"), asset.get("version")) != (CLIENT, version):
            raise SystemExit(f"asset {name!r} is not a {CLIENT} {version} asset")
        if not isinstance(name, str) or not ASSET.fullmatch(name):
            raise SystemExit(f"asset {name!r} is not a runtime binary")
        if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
            raise SystemExit(f"asset {name} has no SHA-256")
        if type(size) is not int or not 0 < size <= MAX_ASSET:
            raise SystemExit(f"asset {name} has no usable size")
        if platform(name) in assets:
            raise SystemExit(f"asset {name} is listed twice")
        body = fetch(root + name, MAX_ASSET)
        if len(body) != size or hashlib.sha256(body).hexdigest() != digest:
            raise SystemExit(f"{name} as served does not match manifest.json")
        assets[platform(name)] = {"file": name, "sha256": digest, "size": size}
    missing = [target for target in REQUIRED if target not in assets]
    if missing:
        raise SystemExit("no runtime for " + ", ".join(missing))
    return {"version": version, "base": BASE, "commit": commit,
            "assets": {target: assets[target] for target in sorted(assets)}}


def main(arguments):
    if len(arguments) != 1:
        raise SystemExit(__doc__.split("\n\n")[1].strip())
    target = Path(__file__).resolve().parents[1] / "release.json"
    current = json.loads(target.read_text(encoding="utf-8")) if target.exists() else None
    record = pin(arguments[0], current)
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"release.json pins {record['version']} ({len(record['assets'])} runtimes)")


if __name__ == "__main__":
    main(sys.argv[1:])
