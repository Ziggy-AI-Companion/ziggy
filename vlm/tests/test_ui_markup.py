from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

class Controls(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=[]; self.in_details=0; self.observation_in_details=None
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='details': self.in_details+=1
        if 'id' in attrs:
            self.ids.append(attrs['id'])
            if attrs['id']=='latestObservation': self.observation_in_details=self.in_details>0
    def handle_endtag(self, tag):
        if tag=='details': self.in_details-=1

def test_all_script_controls_exist_once_and_description_is_visible():
    parser=Controls();parser.feed((ROOT/'index.html').read_text())
    # The Reachy settings are mounted by the companion script on connected Macs.
    panel=(ROOT/'companion.js').read_text().split("panel.insertAdjacentHTML('beforeend',`",1)[1].split('`',1)[0]
    parser.feed(panel)
    counts=Counter(parser.ids)
    assert all(n==1 for n in counts.values())
    for name in ('ui.js','native-voice.js','model-library.js','conversation.js','monitoring.js','safety.js','care.js'):
        for control in re.findall(r"(?:\$|action)\('([^']+)'",(ROOT/name).read_text()):
            assert counts[control]==1, (name,control)
    assert parser.observation_in_details is False


def test_all_feature_scripts_are_loaded_by_real_page_in_dependency_order():
    html=(ROOT/'index.html').read_text()
    scripts=re.findall(r'<script\b[^>]*src="([^"]+)"[^>]*>',html)
    expected=['/reachy.js','/ui.js','/native-voice.js','/model-library.js','/conversation.js','/monitor-core.js','/monitoring.js','/safety.js','/care.js','/companion.js','/diagnostics.js']
    assert scripts==expected
    assert all((ROOT/path.lstrip('/')).is_file() for path in scripts)
