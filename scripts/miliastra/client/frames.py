"""Only pictures from a synthetic joint test on the final GIL. No desktop or gameplay recording."""
import base64
import json
from pathlib import Path

from authoring_io import DiagnosticError, sha

MAX_IMAGES = 80
MAX_BYTES = 12 * 1024 * 1024


class Screens:
    def __init__(self, clients, capture):
        self.seats = {player: n for n, player in enumerate(clients, 1)}
        self.capture = capture is True
        self.observe = capture == 'screens'
        self.samples = []
        self.observed = {}
        self.images = {}
        self.frames = []
        self.actions = {}
        self.length = 0
        self.omitted = 0
        self.checked = 0

    def note(self, step):
        if step['op'] in ('tap', 'restart_client'):
            self.actions.setdefault(step['client'], []).append(step)

    def check(self, host, client, name, value, index, time):
        info = host.inspect_text(name, value, capture=self.capture)
        self.checked += 1
        if issue := info.get('issue'):
            reason = issue['message'].partition(' — ')[2]
            raise DiagnosticError('joint.text_not_visible', '画面中看不到完整的「' + value + '」。' + reason,
                                  phase='step', step_index=index, time=time, client=client, control=name,
                                  expected=value, actual=issue.get('actual'))
        if not self.capture:
            return
        data = info['image']
        digest = sha(base64.b64decode(data, validate=True))
        actions = self.actions.pop(client, [])
        seat = self.seats[client]
        if self.frames and not actions and self.frames[-1]['player'] == seat and self.frames[-1]['image'] == digest:
            if value not in self.frames[-1]['text']:
                self.frames[-1]['text'].append(value)
            return
        if (self.omitted or len(self.frames) >= MAX_IMAGES
                or (digest not in self.images and self.length + len(data) > MAX_BYTES)):
            self.omitted += 1
            return
        if digest not in self.images:
            self.length += len(data)
            self.images[digest] = data
        frame = {'player': seat, 'image': digest, 'step': index, 'text': [value], 'time': round(time, 4)}
        if actions:
            frame['action'] = actions[-1]['op']
            frame['taps'] = sum(a['op'] == 'tap' for a in actions)
            if frame['action'] == 'tap':
                frame['point'] = [actions[-1]['x'] / info['width'], 1 - actions[-1]['y'] / info['height']]
        self.frames.append(frame)

    def sample(self, host, client, index, time):
        """Take an observation, never count a paint list as a visibility assertion."""
        if len(self.samples) >= 12:
            raise ValueError('一次最多取十二张观察画面')
        view = host.request('screen', capture=self.observe)
        item = {'player': self.seats[client], 'step': index, 'time': round(time, 4), 'text': view['text']}
        if self.observe:
            self.length += len(view['image'])
            if self.length > MAX_BYTES:
                raise ValueError('观察画面过大，请减少取样次数')
            digest = sha(base64.b64decode(view['image'], validate=True))
            item['image'] = digest
            self.observed[digest] = view['image']
        self.samples.append(item)

    def report(self):
        report = {'screens': self.samples} if self.samples else {}
        if self.observed:
            report['_observed_images'] = self.observed
        if not self.checked:
            return report
        return {**report, 'rendered_text_checks': self.checked, **({'keyframes': self.frames, 'omitted_frames': self.omitted,
                                                         '_screen_images': self.images} if self.capture else {})}


def export(level, report, level_sha256):
    """Take images out of the machine report before writing a local review."""
    images = report.pop('_screen_images', {})
    frames = report.get('keyframes', [])
    if not images or not frames or not level_sha256:
        return None
    data = {'level': level_sha256, 'images': images, 'frames': frames, 'omitted': report['omitted_frames']}
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', '\\u003c')
    view = Path(__file__).with_name('replay.html').read_text(encoding='utf-8')
    target = level / 'replay.html'
    target.write_bytes(view.replace('@@STEPS@@', encoded).encode('utf-8'))
    return {'status': 'passed', 'scope': 'synthetic_ui_keyframes', 'level_sha256': level_sha256,
            'frames': len(frames), 'omitted': report['omitted_frames'], 'path': target.name,
            'rendered_text_checks': report['rendered_text_checks'], 'interactive': False}
