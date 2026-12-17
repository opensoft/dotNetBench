"""Exercise the Compose startup command without a daemon, sudo, or a real home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ProjectPathTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = subprocess.check_output(
            ["docker", "compose", "-f", ".devcontainer/docker-compose.yml",
             "config", "--format", "json"], cwd=ROOT
        )
        cls.cmd = json.loads(config)["services"]["dotnet-bench"]["command"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.alias = self.home / "projects"
        self.mount = self.home / "mounted projects"
        self.mount.mkdir()
        # Only these programs are on PATH. Never invoke a real sudo or sleep.
        for name in ("id", "ln"):
            (self.home / name).symlink_to(shutil.which(name))
        (self.home / "sudo").symlink_to(shutil.which("true"))
        (self.home / "sleep").write_text('#!/bin/sh\ntest "$1" = infinity && echo ready\n')
        (self.home / "sleep").chmod(0o700)

    def start(self, *, conflict=False):
        # Compose config escapes dollars for another round of YAML parsing.
        script = self.cmd[-1].replace("$$", "$").replace("/workspace/projects", '"$MOUNT"')
        result = subprocess.run(
            [*self.cmd[:-1], script], capture_output=True, text=True, timeout=5,
            env={"HOME": str(self.home), "PATH": str(self.home), "MOUNT": str(self.mount)},
        )
        if conflict:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("ready", result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "ready")

    def test_fresh_and_repeated_start(self):
        self.start()
        self.assertTrue(self.alias.samefile(self.mount))
        inode = self.alias.lstat().st_ino
        self.start()
        self.assertEqual(self.alias.lstat().st_ino, inode)

    def test_no_project_mount(self):
        self.mount.rmdir()
        self.start()
        self.assertFalse(os.path.lexists(self.alias))

    def test_conflicting_directory_is_preserved(self):
        self.alias.mkdir()
        (self.alias / "work").write_text("keep")
        self.start(conflict=True)
        self.assertEqual((self.alias / "work").read_text(), "keep")
        self.assertEqual(len(list(self.alias.iterdir())), 1)

    def test_link_to_other_projects_is_preserved(self):
        other = self.home / "other"
        other.mkdir()
        self.alias.symlink_to(other)
        self.start(conflict=True)
        self.assertTrue(self.alias.samefile(other))
        self.assertEqual(list(other.iterdir()), [])

    def test_dangling_link_is_preserved(self):
        self.alias.symlink_to("missing")
        self.start(conflict=True)
        self.assertEqual(os.readlink(self.alias), "missing")

    def test_conflicting_file_is_preserved(self):
        self.alias.write_text("keep")
        self.start(conflict=True)
        self.assertEqual(self.alias.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
