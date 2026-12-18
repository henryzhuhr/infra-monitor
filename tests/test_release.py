import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ReleaseTest(unittest.TestCase):
    def check_release(self, version, project, tag):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / 'scripts/check-release.py'
            script.parent.mkdir()
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'scripts/check-release.py', script)
            (root / 'VERSION').write_text(version)
            (root / 'CHANGELOG.md').write_text(f'## [{version}] - 2026-01-01\n')
            (root / 'pyproject.toml').write_text(f'[project]\nname = "sample"\nversion = "{project}"\n')
            return subprocess.run([sys.executable, script, tag], capture_output=True, text=True)

    def test_candidate(self):
        for project in ('0.2.0-rc.1', '0.2.0rc1'):
            result = self.check_release('0.2.0-rc.1', project, 'v0.2.0-rc.1')
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrong_project_version(self):
        for project in ('0.2.0rc2', '0.2.0'):
            result = self.check_release('0.2.0-rc.1', project, 'v0.2.0-rc.1')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Project version does not match', result.stderr)

    def test_tag_requires_exact_semver(self):
        result = self.check_release('0.2.0-rc.1', '0.2.0rc1', 'v0.2.0rc1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Tag does not match', result.stderr)
