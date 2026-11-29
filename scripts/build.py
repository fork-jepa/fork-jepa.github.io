from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit
import json
import shutil
root = Path(__file__).resolve().parents[1]
class Check(HTMLParser):
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'img':
            assert a.get('alt'), 'Image missing alt text'
        for key in ('href', 'src'):
            v = a.get(key, '')
            if v and not v.startswith(('https:', 'http:', '#', 'data:')):
                assert (root / urlsplit(v).path).is_file(), f'Missing resource: {v}'
html = (root / 'index.html').read_text()
Check().feed(html)
assert html.count('Coming soon') == 2
assert 'Anonymous' in html
assert 'CONFIDENTIAL' not in html and 'TBD' not in html
assert not list(root.glob('**/*.pdf')), 'PDF must not be packaged'

manifest = json.loads((root / 'static/media/gallery/manifest.json').read_text())
source = (root / 'static/js/gallery-replay-data.js').read_text()
replays = json.loads(source.removeprefix('window.forkGalleryReplays = ').strip().removesuffix(';'))
assert {scene['file'] for scene in manifest['files']} <= replays.keys(), 'Gallery replays missing from the manifest export'
catalog = (root / 'static/js/gallery-data.js').read_text()
gallery = json.loads(catalog.removeprefix('window.forkGallery = ').strip().removesuffix(';'))
assert all(scene['file'] in replays for group in gallery.values() for scene in group['cases']), 'Selected gallery scene has no replay'
for replay in replays.values():
    assert (root / replay['preview']).is_file(), f"Missing scene preview: {replay['preview']}"
    if 'atlas' in replay:
        assert (root / replay['atlas']).is_file(), f"Missing replay frames: {replay['atlas']}"

out = root / 'dist'
if out.exists(): shutil.rmtree(out)
out.mkdir()
shutil.copy2(root / 'index.html', out / 'index.html')
shutil.copytree(root / 'static', out / 'static')
print('Build passed: all local resources exist; static site written to dist/')
