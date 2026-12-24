"""Image-to-video adapters. Only the selected provider gets a key and a frame."""
import base64
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from wan_local import InputError, WanLocal

# Clip durations are billing inputs, not edit lengths.
FAL = {
    'fal-kling': ('kling-video/v2.6/pro/image-to-video', 5),
    'fal-wan': ('wan/v2.2-5b/image-to-video', 93 / 24),
    'fal-seedance': ('bytedance/seedance/v1/pro/image-to-video', 5),
    'fal-veo': ('veo3.1/fast/image-to-video', 4),
    'fal-hailuo': ('minimax/hailuo-02/standard/image-to-video', 6),
}
MODELS = {
    **{key: ('fal-ai/' + path, duration) for key, (path, duration) in FAL.items()},
    'wan': ('Wan-AI/Wan2.2-TI2V-5B-Diffusers', None),
    'runway': ('gen4_turbo', 5),
    'kling': ('kling-v2-6', 5),
    'ark': (None, 5),
    'veo': ('veo-3.1-generate-001', 4),
    'gemini': (None, 4),
}
SEEDED = {'wan', 'fal-wan', 'fal-seedance', 'fal-veo', 'runway', 'veo', 'gemini'}
FAL_HOST = 'https://queue.fal.run'
RUNWAY = 'https://api.dev.runwayml.com/v1'
KLING = 'https://api-singapore.klingai.com/v1/videos/image2video'
ARK = 'https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks'
GOOGLE = 'https://generativelanguage.googleapis.com/v1beta'
CLOUD = 'https://us-central1-aiplatform.googleapis.com/v1'
LIMIT = 96 * 1024 * 1024


def model_spec(provider, model=None):
    if provider not in MODELS:
        raise InputError('Unknown video provider.')
    default, duration = MODELS[provider]
    if default and model and model != default:
        raise InputError('Use a supported model preset.')
    if default:
        return default, duration
    if not isinstance(model, str) or not re.fullmatch(r'[a-zA-Z0-9._-]{2,100}', model):
        raise InputError('Set the exact video model ID in the brief.')
    if provider == 'gemini' and (not model.startswith('veo-') or 'preview' in model):
        raise InputError('Retired Veo preview. Use a verified GA model, veo or fal-veo.')
    if provider == 'ark' and not model.startswith(('doubao-seedance-', 'ep-')):
        raise InputError('Expected a Seedance model or Ark endpoint ID.')
    return model, duration


def env(key):
    item = os.environ.get(key)
    if not item or '\n' in item or '\r' in item:
        if key.endswith('_DIR'):
            raise InputError(key + ' is not set, so the local model cannot be found. Point it to the model folder, or '
                             'choose a hosted service in the brief. Run: python3 -B scripts/cs_setup.py')
        raise InputError('The key ' + key + ' for the service chosen in the brief is not set on this computer. Create it in '
                         'your account with that service and set it in the terminal that runs this skill, never in the '
                         'chat. Run: python3 -B scripts/cs_setup.py')
    return item


def b64(data):
    return base64.b64encode(data).decode('ascii')


def jwt():
    def part(data):
        return base64.urlsafe_b64encode(data).rstrip(b'=')
    now = int(time.time())
    claims = {'iss': env('KLING_ACCESS_KEY'), 'nbf': now - 5, 'exp': now + 1800}
    body = part(b'{"alg":"HS256","typ":"JWT"}') + b'.' + part(json.dumps(claims).encode())
    signature = hmac.new(env('KLING_SECRET_KEY').encode(), body, hashlib.sha256).digest()
    return (body + b'.' + part(signature)).decode('ascii')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check_url(url, host=None):
    u = urllib.parse.urlsplit(url)
    if (u.scheme != 'https' or u.username is not None or u.port not in (443, None)
            or not u.hostname or (host and u.hostname != host)):
        raise InputError('Unexpected result URL.')
    if not host:
        for item in socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM):
            if not ipaddress.ip_address(item[4][0]).is_global:
                raise InputError('Nonpublic result host.')


class Transport:
    """Separate authenticated control calls from unsigned CDN downloads."""
    def __init__(self):
        self.client = urllib.request.build_opener(NoRedirect())

    def request(self, url, headers, payload=None, binary=False):
        data = None if payload is None else json.dumps(payload).encode()
        headers = dict(headers)
        if data is not None:
            headers['Content-Type'] = 'application/json'
        try:
            req = urllib.request.Request(url, data, headers)
            with self.client.open(req, timeout=90) as response:
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise InputError('Provider response exceeds limit.')
            return raw if binary else json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f'Video service HTTP {exc.code}. Check account before retry.') from None
        except (OSError, ValueError, EOFError):
            raise RuntimeError('Video service transfer failed. Reconcile before retry.') from None

    def media(self, url, headers=None):
        check_url(url, 'generativelanguage.googleapis.com' if headers else None)
        return self.request(url, headers or {}, binary=True)


def keyframe(path, aspect):
    from PIL import Image, ImageOps
    with Image.open(path) as src:
        if src.format not in ('JPEG', 'PNG') or src.width * src.height > 32000000:
            raise InputError('Use a JPEG or PNG up to 32 megapixels.')
        size = (1280, 720) if aspect == '16:9' else (720, 1280)
        rgb = ImageOps.fit(ImageOps.exif_transpose(src).convert('RGB'), size)
        buf = io.BytesIO()
        rgb.save(buf, 'JPEG', quality=94)
        return b64(buf.getvalue())


def poll(read, state, pause):
    for _ in range(180):
        result = read()
        status = state(result).upper()
        if status in {'COMPLETED', 'SUCCESS', 'SUCCEED', 'SUCCEEDED', 'DONE'}:
            return result
        if status in {'CANCELED', 'CANCELLED', 'FAILED', 'ERROR', 'EXPIRED', 'ABORTED'}:
            raise RuntimeError('Provider rejected or stopped the job. Check billing before retry.')
        pause(5)
    raise RuntimeError('Result pending. Check the account, do not submit again.')


def job_id(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9_-]{1,160}', value):
        raise InputError('Missing or invalid job ID.')
    return value


class Remote:
    def __init__(self, provider, model, output, transport=None, pause=time.sleep):
        self.provider = provider
        self.model, self.duration = model_spec(provider, model)
        self.output = Path(output)
        self.http = transport or Transport()
        self.pause = pause

    def generate(self, image, prompt, negative, seconds, aspect, seed):
        if not 0 < seconds <= self.duration or aspect not in ('16:9', '9:16'):
            raise InputError('This preset has no clip long enough for the shot, or the aspect is unsupported.')
        enc = keyframe(image, aspect)
        uri = 'data:image/jpeg;base64,' + enc
        p, duration, model = self.provider, self.duration, self.model
        guide = prompt + ' Avoid ' + negative
        request = self.http.request
        if p in FAL:
            headers = {'Authorization': 'Key ' + env('FAL_KEY')}
            settings = {
                'fal-kling': dict(start_image_url=uri, duration='5', generate_audio=False,
                                  negative_prompt=negative),
                'fal-hailuo': dict(image_url=uri, duration='6', resolution='768P',
                                   prompt=guide, prompt_optimizer=False),
                'fal-veo': dict(image_url=uri, duration='4s', aspect_ratio=aspect, seed=seed,
                                resolution='720p', generate_audio=False, negative_prompt=negative),
                'fal-wan': dict(image_url=uri, num_frames=93, frames_per_second=24, seed=seed,
                                aspect_ratio=aspect, negative_prompt=negative, resolution='720p'),
                'fal-seedance': dict(image_url=uri, prompt=guide, duration='5', seed=seed,
                                     aspect_ratio=aspect, resolution='720p'),
            }
            receipt = request(f'{FAL_HOST}/{model}', headers, {'prompt': prompt, **settings[p]})
            for key in ('status_url', 'response_url'):
                check_url(receipt[key], 'queue.fal.run')
            poll(lambda: request(receipt['status_url'], headers), lambda r: r['status'], self.pause)
            media = self.http.media(request(receipt['response_url'], headers)['video']['url'])
        elif p == 'ark':
            headers = {'Authorization': 'Bearer ' + env('ARK_API_KEY')}
            content = [{'type': 'text', 'text': guide},
                       {'type': 'image_url', 'image_url': {'url': uri}, 'role': 'first_frame'}]
            body = dict(model=model, content=content, duration=duration, resolution='720p',
                        ratio='adaptive', generate_audio=False)
            task = job_id(request(ARK, headers, body)['id'])
            result = poll(lambda: request(f'{ARK}/{task}', headers), lambda r: r['status'], self.pause)
            media = self.http.media(result['content']['video_url'])
        elif p == 'kling':
            headers = {'Authorization': 'Bearer ' + jwt()}
            body = dict(model_name=model, mode='pro', image=enc, prompt=prompt,
                        negative_prompt=negative, duration=str(duration), sound='off')
            task = job_id(request(KLING, headers, body)['data']['task_id'])
            result = poll(lambda: request(f'{KLING}/{task}', headers)['data'],
                          lambda r: r['task_status'], self.pause)
            media = self.http.media(result['task_result']['videos'][0]['url'])
        elif p == 'runway':
            headers = {'Authorization': 'Bearer ' + env('RUNWAYML_API_SECRET'),
                       'X-Runway-Version': '2024-11-06'}
            ratio = '1280:720' if aspect == '16:9' else '720:1280'
            body = dict(model=model, promptImage=uri, promptText=guide, duration=duration,
                        seed=seed, ratio=ratio)
            task = job_id(request(f'{RUNWAY}/image_to_video', headers, body)['id'])
            result = poll(lambda: request(f'{RUNWAY}/tasks/{task}', headers),
                          lambda r: r['status'], self.pause)
            media = self.http.media(result['output'][0])
        else:
            media = self.google(enc, prompt, negative, aspect, seed)
        if not isinstance(media, bytes) or media[4:8] != b'ftyp':
            raise InputError('No MP4 in provider result.')
        with self.output.open('xb') as output:
            output.write(media)
        return self.output

    def google(self, enc, prompt, negative, aspect, seed):
        request = self.http.request
        if self.provider == 'gemini':
            headers = {'x-goog-api-key': env('GEMINI_API_KEY')}
            base = f'{GOOGLE}/models/{self.model}'
            if 'predictLongRunning' not in request(base, headers).get('supportedGenerationMethods', []):
                raise InputError('This Gemini account does not offer this Veo model.')
        else:
            project = job_id(env('GOOGLE_CLOUD_PROJECT'))
            headers = {'Authorization': 'Bearer ' + env('GOOGLE_ACCESS_TOKEN')}
            base = f'{CLOUD}/projects/{project}/locations/us-central1/publishers/google/models/{self.model}'
        frame = {'bytesBase64Encoded': enc, 'mimeType': 'image/jpeg'}
        params = dict(sampleCount=1, aspectRatio=aspect, durationSeconds=4, resolution='720p',
                      negativePrompt=negative, seed=seed, generateAudio=False)
        operation = request(base + ':predictLongRunning', headers,
                            {'instances': [{'prompt': prompt, 'image': frame}], 'parameters': params})['name']

        def read():
            if self.provider == 'gemini':
                if not re.fullmatch(r'[A-Za-z0-9_./-]+', operation) or '..' in operation:
                    raise InputError('Invalid Google operation.')
                return request(f'{GOOGLE}/{operation}', headers)
            return request(base + ':fetchPredictOperation', headers, {'operationName': operation})

        result = poll(read, lambda r: 'ERROR' if r.get('error') else
                      ('DONE' if r.get('done') else 'PENDING'), self.pause)['response']
        if self.provider == 'gemini':
            uri = result['generateVideoResponse']['generatedSamples'][0]['video']['uri']
            return self.http.media(uri, headers)
        return base64.b64decode(result['videos'][0]['bytesBase64Encoded'], validate=True)


def adapter(provider, model, output):
    if provider == 'wan':
        return WanLocal(env('WAN_MODEL_DIR'), output)
    keys = {
        'kling': ('KLING_ACCESS_KEY', 'KLING_SECRET_KEY'), 'runway': ('RUNWAYML_API_SECRET',),
        'veo': ('GOOGLE_CLOUD_PROJECT', 'GOOGLE_ACCESS_TOKEN'), 'gemini': ('GEMINI_API_KEY',),
        'ark': ('ARK_API_KEY',),
    }
    for name in (('FAL_KEY',) if provider in FAL else keys[provider]):
        env(name)
    return Remote(provider, model, output)
