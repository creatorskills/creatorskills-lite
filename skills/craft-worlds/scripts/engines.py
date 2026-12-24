"""Keep World City's two standalone adapters unchanged. Extend only the payloads with documented tails."""
import base64
import io
import re
from pathlib import Path
from PIL import Image
from direct import require
from video_models import Transport, adapter, keyframe, env, FAL_HOST, ARK, GOOGLE, InputError


def form(client, url, headers, fields, files):
    """Multipart POST for image edits; the shared JSON transport stays byte-identical to World City."""
    if not isinstance(client, Transport):
        return client.form(url, headers, fields, files)
    import json, uuid, urllib.error, urllib.request
    b = 'cw' + uuid.uuid4().hex
    body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                    for k, v in fields.items())
    for k, name, data in files:
        body += (f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                 'Content-Type: image/png\r\n\r\n').encode() + data + b'\r\n'
    body += f'--{b}--\r\n'.encode()
    req = urllib.request.Request(url, body, dict(headers, **{'Content-Type': 'multipart/form-data; boundary=' + b}))
    try:
        with client.client.open(req, timeout=300) as response:
            raw = response.read(96 * 1024 * 1024 + 1)
        require(len(raw) <= 96 * 1024 * 1024, 'Provider response exceeds limit.')
        return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'Image service HTTP {exc.code}. Check account before retry.') from None
    except (OSError, ValueError, EOFError):
        raise RuntimeError('Image service transfer failed. Reconcile before retry.') from None


def still(spec, prompt, seed, dest, http=None, master=None):
    ip, model = spec['provider'], spec['model']
    if ip == 'flux':
        import torch
        from diffusers import FluxPipeline
        weights = Path(env('FLUX_MODEL_DIR'))
        require(weights.is_dir() and torch.cuda.is_available(), 'Install local FLUX.1-schnell and CUDA.')
        pipe = FluxPipeline.from_pretrained(str(weights), torch_dtype=torch.bfloat16,
                                             local_files_only=True, use_safetensors=True)
        pipe.enable_model_cpu_offload()
        image = pipe(prompt, width=1024, height=576, num_inference_steps=4, guidance_scale=0.,
                     generator=torch.Generator('cpu').manual_seed(seed)).images[0]
    else:
        client = http or Transport()
        ref = base64.b64encode(master.read_bytes()).decode('ascii') if master else None
        if ref:
            prompt = ('The attached turnaround is the character. Draw this same individual: the same head-to-body ratio, '
                      'face, eyes, limb length, silhouette and marking. Take only the character from it, never its layout, '
                      'its plain background or its surface. Draw it once, in one scene. ' + prompt)
        if ip == 'banana':
            require(re.fullmatch(r'gemini-[a-zA-Z0-9.-]+', model), 'Select a Gemini image model.')
            parts = [dict(text=prompt)]
            if ref:
                parts.append(dict(inlineData=dict(mimeType='image/png',data=ref)))
            result = client.request(f'{GOOGLE}/models/{model}:generateContent',
                                    {'x-goog-api-key':env('GEMINI_API_KEY')},
                                    dict(contents=[dict(parts=parts)],
                                         generationConfig=dict(responseModalities=['IMAGE'],
                                                               imageConfig=dict(aspectRatio='16:9'))))
            parts = result['candidates'][0]['content']['parts']
            data = next(p['inlineData']['data'] for p in parts if 'inlineData' in p)
        else:
            require(ip in ('seedream','gpt'), 'Unknown image engine.')
            if ip == 'gpt' and ref:
                # Edits with the accepted turnaround keep identity, proportions and the mark across worlds.
                auth = {'Authorization':'Bearer '+env('OPENAI_API_KEY')}
                result = form(client, 'https://api.openai.com/v1/images/edits', auth,
                                     dict(model=model, prompt=prompt, size='1536x1024', quality='high', n='1'),
                                     [('image[]', 'master.png', master.read_bytes())])
                data = result['data'][0]['b64_json']
                image = Image.open(io.BytesIO(base64.b64decode(data, validate=True)))
                require(image.width*image.height <= 32000000, 'Unexpected keyframe dimensions.')
                image.convert('RGB').save(dest, format='PNG')
                return
            if ip == 'gpt':
                url, name = 'https://api.openai.com/v1/images/generations', 'OPENAI_API_KEY'
                args = dict(size='1536x1024', quality='high', n=1)
            else:
                url, name = 'https://ark.cn-beijing.volces.com/api/v3/images/generations', 'ARK_API_KEY'
                args = dict(size='2K', response_format='b64_json', sequential_image_generation='disabled')
                if ref:
                    args['image'] = 'data:image/png;base64,'+ref
            result = client.request(url, {'Authorization':'Bearer '+env(name)},
                                    dict(model=model, prompt=prompt, **args))
            data = result['data'][0]['b64_json']
        image = Image.open(io.BytesIO(base64.b64decode(data, validate=True)))
    require(image.width*image.height <= 32000000, 'Unexpected keyframe dimensions.')
    image.convert('RGB').save(dest, format='PNG')


class Ends(Transport):
    def __init__(self, last):
        super().__init__()
        self.uri = 'data:image/jpeg;base64,' + keyframe(last,'16:9')

    def request(self, url, headers, payload=None, binary=False):
        if payload is not None:
            if url == ARK:
                payload['content'].append(dict(type='image_url',role='last_frame',image_url={'url':self.uri}))
            elif url in (FAL_HOST+'/fal-ai/kling-video/v2.6/pro/image-to-video',
                         FAL_HOST+'/fal-ai/bytedance/seedance/v1/pro/image-to-video'):
                payload['end_image_url'] = self.uri
            else:
                raise InputError('Undeclared ending frame transport.')
        return super().request(url, headers, payload, binary)


def animate(spec, job, dest):
    if spec.get('card'):
        from provider import video_cards
        card = video_cards.load(spec['card']['name'])
        config = dict(spec['card'],first_last=bool(job.get('last')))
        return video_cards.execute(card,config,job['first'],dest,job['prompt'],
                                   job['negative'],'16:9',job['seed'],job.get('last'))
    engine = adapter(spec['provider'], spec['model'], dest)
    if job.get('last'):
        engine.http = Ends(job['last'])
    # The v1 remote facade accepts edit requests up to 3 s. Its API always
    # renders a fixed preset length. direct.plan checks and prices that length.
    duration = job['seconds'] if spec['provider']=='wan' else min(3, job['seconds'])
    engine.generate(job['first'],job['prompt'],job['negative'],duration,'16:9',job['seed'])
