"""Generate a user LaunchAgent without installing it."""
import plistlib
import shutil
import sys
from pathlib import Path

uv = shutil.which('uv')
if not uv:
    sys.exit('Install uv first')
output = Path.home() / 'Library/Caches/infra-monitor/metrics/mac.prom'
collector = Path(__file__).resolve().with_name('collector.py')
plistlib.dump({
    'Label': 'local.infra-monitor.macos',
    'ProgramArguments': [uv, 'run', '--offline', str(collector), '--output', str(output)],
    'StartInterval': 120,
    'RunAtLoad': True,
}, sys.stdout.buffer)
