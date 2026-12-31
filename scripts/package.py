#!/usr/bin/env python3
"""Package source without models, device configuration, logs or account data."""
import hashlib
import tarfile
from pathlib import Path
root = Path(__file__).resolve().parent.parent
out = root / 'dist'
out.mkdir(exist_ok=True)
archive = out / 'phone-assistant-0.1.0-source.tar.gz'
files = [root / 'install.sh', root / 'dependencies.json', root / 'README.md', root / '运行指南.md', root / 'requirements.txt']
for folder in ['assistant', 'web', 'scripts', 'android', 'tests', 'vendor']:
    files.extend(path for path in (root / folder).rglob('*') if path.is_file()
                 and not any(part in ('__pycache__', '.gradle', 'build', '.idea') for part in path.parts)
                 and path.name not in ('local.properties',))
# Only deployable edited cues; never include original Sound continuation files.
for name in ['record-start.wav','record-stop.wav','validation.json']:
    path=root/'assets/audio'/name
    if path.is_file():files.append(path)
with tarfile.open(archive, 'w:gz') as tar:
    for path in sorted(set(files)):
        tar.add(path, arcname='phone-assistant/' + str(path.relative_to(root)), recursive=False)
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
(archive.with_suffix(archive.suffix + '.sha256')).write_text(digest + '  ' + archive.name + '\n')
print(archive)
