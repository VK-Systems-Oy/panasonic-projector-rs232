"""Exercise the Marketplace manifest checks without GitHub or production HA."""

import json
import os
import struct
import unittest
from pathlib import Path

from homeassistant.components.marketplace.repositories.base import RepositoryManifest
from homeassistant.components.marketplace.repositories.integration import (
    _check_loadable_manifest,
)

ROOT = Path(__file__).parent


class MarketplaceTest(unittest.TestCase):
    def test_package(self):
        (component,) = (ROOT / "custom_components").glob("*/manifest.json")
        folder = component.parent
        meta = json.loads(component.read_text())
        raw = json.loads((ROOT / "hacs.json").read_text())
        repo = RepositoryManifest.from_dict(raw)
        self.assertEqual(repo.name, meta["name"])
        self.assertEqual(repo.homeassistant, raw["homeassistant"])
        self.assertFalse(repo.zip_release)
        _check_loadable_manifest(folder, folder.name)
        for field in ("documentation", "issue_tracker", "codeowners"):
            self.assertTrue(meta[field])
        if os.getenv("GITHUB_REF_TYPE") == "tag":
            self.assertEqual(meta["version"], os.environ["GITHUB_REF_NAME"])
        self.assertEqual(
            [p.name for p in (folder / "translations").glob("*.json")], ["en.json"]
        )
        for path in folder.rglob("*.json"):
            json.loads(path.read_text())
        for prefix in ("icon", "logo", "dark_logo"):
            for suffix, size in (("", 256), ("@2x", 512)):
                data = (folder / "brand" / f"{prefix}{suffix}.png").read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                width, height = struct.unpack(">II", data[16:24])
                self.assertEqual(height, size)
                self.assertEqual(width == size, prefix == "icon")


if __name__ == "__main__":
    unittest.main()
