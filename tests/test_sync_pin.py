"""The pin is written only for a complete release whose served bytes match its manifest."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_pin  # noqa: E402

VERSION = "0.2.0"
ROOT = sync_pin.BASE + VERSION + "/"
NAMES = [f"ork-meter-opencode-runtime-{target}" + (".exe" if target.startswith("windows") else "")
         for target in sync_pin.REQUIRED]
# A runtime no client requires: pinned when delivered, never a stand-in.
OPTIONAL = "ork-meter-opencode-runtime-windows-arm64.exe"


def release(names=NAMES, **changes):
    """A served release: URL -> bytes, with a manifest that describes it."""
    served = {ROOT + name: f"synthetic runtime {name}".encode() for name in names}
    manifest = {"schema": 1, "tag": "v" + VERSION, "version": VERSION, "commit": "a" * 40,
                "assets": [{"client": "opencode", "version": VERSION, "file": name,
                            "sha256": hashlib.sha256(served[ROOT + name]).hexdigest(),
                            "size": len(served[ROOT + name])} for name in names]}
    manifest.update(changes)
    served[ROOT + "manifest.json"] = json.dumps(manifest).encode()
    return served


def pin(served, current=None):
    return sync_pin.pin(VERSION, current, fetch=lambda url, limit: served[url])


class SyncPin(unittest.TestCase):
    def test_a_complete_release_is_pinned_by_platform(self):
        served = release()
        record = pin(served)
        self.assertEqual((record["version"], record["base"], record["commit"]),
                         (VERSION, sync_pin.BASE, "a" * 40))
        self.assertEqual(sorted(record["assets"]), sorted(sync_pin.REQUIRED))
        windows = record["assets"]["windows-amd64"]
        self.assertEqual(windows["file"], "ork-meter-opencode-runtime-windows-amd64.exe")
        self.assertEqual(windows["sha256"], hashlib.sha256(served[ROOT + windows["file"]]).hexdigest())

    def test_served_bytes_that_differ_from_the_manifest_are_refused(self):
        served = release()
        served[ROOT + NAMES[0]] += b"tampered"
        with self.assertRaisesRegex(SystemExit, "does not match manifest.json"):
            pin(served)

    def test_a_release_missing_a_platform_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "no runtime for windows-amd64"):
            pin(release(NAMES[:-1] + [OPTIONAL]))

    def test_a_package_that_is_not_a_runtime_binary_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "not a runtime binary"):
            pin(release([f"ork-meter-opencode-{VERSION}.zip"]))

    def test_a_manifest_for_another_version_or_client_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "does not describe this version"):
            pin(release(version="0.2.1"))
        served = release()
        manifest = json.loads(served[ROOT + "manifest.json"])
        manifest["assets"][0]["client"] = "codex"
        served[ROOT + "manifest.json"] = json.dumps(manifest).encode()
        with self.assertRaisesRegex(SystemExit, "is not a opencode 0.2.0 asset"):
            pin(served)

    def test_the_pin_only_moves_forward(self):
        for pinned in (VERSION, "0.3.0"):
            with self.assertRaisesRegex(SystemExit, "must advance the version"):
                pin(release(), {"version": pinned})
        self.assertEqual(pin(release(), {"version": "0.1.9"})["version"], VERSION)

    def test_a_malformed_version_is_refused_before_any_request(self):
        with self.assertRaisesRegex(SystemExit, "Expected a version"):
            sync_pin.pin("0.2", fetch=lambda url, limit: self.fail("no request expected"))


if __name__ == "__main__":
    unittest.main()
