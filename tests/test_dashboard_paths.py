import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class DashboardPathsTest(unittest.TestCase):
    def test_folder_names_do_not_change_mounts(self):
        providers = yaml.safe_load(
            (ROOT / 'grafana/provisioning/dashboards/home.yml').read_text()
        )['providers']
        mounts = []
        for file in ['compose.yaml', 'devices/raspberry-pi-4b/compose.yaml']:
            volumes = yaml.safe_load((ROOT / file).read_text())['services']['grafana']['volumes']
            mounts.extend(v for v in volumes if '/etc/grafana/dashboards/' in v)
        self.assertCountEqual([p['name'] for p in providers], ['home', 'network', 'services', 'devices'])
        for provider in providers:
            name = provider['name']
            if name == 'home':
                self.assertNotIn('folder', provider)
                self.assertNotIn('folderUid', provider)
            else:
                self.assertEqual(provider['folderUid'], name)
                self.assertTrue(provider['folder'].strip())
                self.assertNotIn('$', provider['folder'])
            path = '/etc/grafana/dashboards/' + name
            self.assertEqual(provider['options']['path'], path)
            self.assertTrue(any(v.split(':')[1] == path
                                or v.split(':')[1].startswith(path + '/') for v in mounts))
        for volume in mounts:
            self.assertNotIn('$', volume)
            self.assertTrue(volume.isascii())
            self.assertTrue((ROOT / volume.split(':')[0]).exists())
