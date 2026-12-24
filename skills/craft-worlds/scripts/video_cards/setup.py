"""Guided model setup, shared by every skill that needs an image or a video model.

The agent runs these commands and talks to the user between them. The script keeps the
order: explain the three routes, record the user's choice, check the key without ever
seeing it in chat or on disk, run one cheapest trial after consent, and only then mark
the route ready. Nothing here chooses a paid service on its own.

State lives in ~/.creatorskills/routes.json. It holds provider names, prices and the
names of environment variables. It never holds a key.
"""
from pathlib import Path
import argparse
import datetime
import hashlib
import http.client
import ipaddress
import json
import os
import socket
import ssl
import sys
import tempfile
from urllib.parse import urlsplit

from . import CardError, digest, endpoint, execute, get, headers, load, need, quote, ROOT

KINDS = ('image', 'video')
ROUTES = {
    'host': 'Your agent already has an image or video generator built in. The skill writes the exact request '
            'for each shot, your agent makes it with its own tool, and the skill imports and checks the file. '
            'Nothing is billed through this skill; your agent plan may count the use.',
    'key': 'You have, or will create, an account with one of the listed providers. You set its API key as an '
           'environment variable on your own machine. The skill calls the provider directly and shows every '
           'price before it spends anything.',
    'local': 'You have your own NVIDIA GPU and the model weights on disk. Nothing leaves your machine and there '
             'is no API charge.',
}
# Where a user gets each key, what to set, and a request that proves the key works without spending.
# check: GET path on the provider API; reject: body field and the values that mean "key refused".
VIDEO = {
    'minimax-h3-global': dict(label='MiniMax Hailuo H3 (global)', keys='https://platform.minimax.io/console/keys',
                              check=dict(path='/v1/query/video_generation?task_id=0',
                                         reject=('base_resp.status_code', (1004, 2049)))),
    'minimax-h3-cn': dict(label='MiniMax Hailuo H3 (China)', keys='https://platform.minimaxi.com/console/keys',
                          check=dict(path='/v1/query/video_generation?task_id=0',
                                     reject=('base_resp.status_code', (1004, 2049)))),
    'minimax-hailuo-23-cn': dict(label='MiniMax Hailuo 2.3 (China)', keys='https://platform.minimaxi.com/console/keys',
                                 check=dict(path='/v1/query/video_generation?task_id=0',
                                            reject=('base_resp.status_code', (1004, 2049)))),
    'kling': dict(label='Kling', keys='https://kling.ai/dev/api-key',
                  check=dict(path='/v1/videos/image2video?pageNum=1&pageSize=1')),
    'runway': dict(label='Runway', keys='https://dev.runwayml.com/', check=dict(path='/v1/organization')),
    'veo': dict(label='Google Veo on Vertex AI', keys='https://console.cloud.google.com/vertex-ai',
                note='Uses a short-lived token: run `gcloud auth print-access-token` yourself and set it as '
                     'GOOGLE_ACCESS_TOKEN, with your project ID in GOOGLE_CLOUD_PROJECT.'),
    'gemini-omni': dict(label='Google Gemini API', keys='https://aistudio.google.com/apikey',
                        check=dict(path='/v1beta/models')),
    'fal': dict(label='fal.ai', keys='https://fal.ai/dashboard/keys'),
    'ark-seedance': dict(label='Volcengine Ark Seedance', keys='https://console.volcengine.com/ark',
                         check=dict(path='/api/v3/contents/generations/tasks?page_size=1')),
}
IMAGE = {
    'gpt': dict(label='OpenAI GPT Image', env='OPENAI_API_KEY', keys='https://platform.openai.com/api-keys',
                base='https://api.openai.com', header=('Authorization', 'Bearer {}'), check=dict(path='/v1/models')),
    'banana': dict(label='Google Gemini image models', env='GEMINI_API_KEY', keys='https://aistudio.google.com/apikey',
                   base='https://generativelanguage.googleapis.com', header=('x-goog-api-key', '{}'),
                   check=dict(path='/v1beta/models')),
    'seedream': dict(label='Volcengine Ark Seedream', env='ARK_API_KEY', keys='https://console.volcengine.com/ark',
                     base='https://ark.cn-beijing.volces.com', header=('Authorization', 'Bearer {}'),
                     check=dict(path='/api/v3/contents/generations/tasks?page_size=1')),
}
LOCAL = {'video': ('wan', 'WAN_MODEL_DIR', 'Wan2.2 TI2V 5B Diffusers snapshot'),
         'image': ('flux', 'FLUX_MODEL_DIR', 'FLUX.1-schnell Diffusers snapshot')}
SET_KEY = ('Set it yourself in the terminal that starts your agent, so the key never appears in this chat or in a '
           'file. macOS or Linux: `read -rs {name} && export {name}` then paste the key and press Enter. '
           'Windows PowerShell: `$env:{name} = Read-Host -MaskInput`. Then start the agent again from that same '
           'terminal and tell me it is done.')
RULE = ('Ask the user which route they want. Never choose a paid service for them, never ask for a key in chat '
        'and never write a key to a file.')


def home():
    return Path.home()/'.creatorskills'


def read():
    path = home()/'routes.json'
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        raise CardError('routes.json is damaged. Remove it and run setup again.') from None
    need(isinstance(data, dict), 'routes.json is damaged. Remove it and run setup again.')
    return {k: v for k, v in data.items() if k in KINDS and isinstance(v, dict)}


def write(routes):
    folder = home()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = json.dumps(routes, indent=2, ensure_ascii=False)+'\n'
    for name, value in os.environ.items():
        # Belt and braces: no environment value that looks like a credential may reach the file.
        need(len(value) < 20 or not any(w in name.upper() for w in ('KEY', 'SECRET', 'TOKEN')) or value not in text,
             'Refusing to store a credential.')
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=folder, delete=False) as tmp:
        tmp.write(text)
    os.replace(tmp.name, folder/'routes.json')


def gpu():
    """True only when a CUDA GPU that can run the local models is really present."""
    try:
        import torch
        return bool(torch.cuda.is_available() and torch.cuda.is_bf16_supported())
    except Exception:
        return False


def local_ready(kind):
    """(ready, what is missing) for the user's own GPU."""
    _, name, what = LOCAL[kind]
    missing = []
    folder = os.environ.get(name)
    if not folder or not (Path(folder)/'model_index.json').is_file():
        missing.append(f'{name} must point to a local {what} (a folder with model_index.json).')
    if not gpu():
        missing.append('PyTorch with a CUDA GPU that supports bfloat16 was not found.')
    return not missing, missing


def env_names(kind, provider):
    if kind == 'image':
        return [IMAGE[provider]['env']]
    auth = load(provider[5:]).get('auth', {})
    return [auth[k] for k in ('env', 'secret_env') if k in auth]+(
        ['GOOGLE_CLOUD_PROJECT'] if provider == 'card:veo' else [])


def env_set(name):
    value = os.environ.get(name)
    return bool(value and value.isascii() and value.isprintable())


def probe(url, auth):
    """One GET to the provider. Returns (status, parsed body or None). No body or header is ever printed."""
    u = urlsplit(url)
    records = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    need(records and all(ipaddress.ip_address(r[4][0]).is_global for r in records),
         'Provider returned a nonpublic address.')
    client = http.client.HTTPSConnection(u.hostname, timeout=30)
    sock = socket.create_connection((records[0][4][0], 443), timeout=30)
    try:
        client.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
        client.request('GET', (u.path or '/')+('?'+u.query if u.query else ''), None, auth)
        response = client.getresponse()
        raw = response.read(1 << 20)
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        return response.status, body
    finally:
        client.close()
        sock.close()


def key_check(kind, provider, transport=probe):
    """Free check that the provider accepts the key: 'accepted', 'refused', 'none' or 'unclear'."""
    if kind == 'image':
        info = IMAGE[provider]
        base, check = info['base'], info.get('check')
        auth = {info['header'][0]: info['header'][1].format(os.environ[info['env']])}
    else:
        card = load(provider[5:])
        base, check = card['base_url'], VIDEO.get(card['name'], {}).get('check')
        auth = headers(card) if check else None
    if not check:
        return 'none'
    url = base+check['path']
    endpoint(url.split('?')[0], [base[8:]])
    try:
        status, body = transport(url, auth)
    except CardError:
        raise
    except Exception:
        return 'unclear'
    if status in (401, 403):
        return 'refused'
    if 200 <= status < 300:
        if 'reject' in check and isinstance(body, dict):
            field, values = check['reject']
            try:
                if get(body, field) in values:
                    return 'refused'
            except (KeyError, IndexError, TypeError, ValueError):
                pass
        return 'accepted'
    return 'unclear'


def offers(skill=None):
    """What can be chosen, in plain words."""
    video = []
    for path in sorted((ROOT/'cards').glob('*.json')):
        card = json.loads(path.read_text(encoding='utf-8'))
        if card['kind'] != 'http':
            continue
        info = VIDEO.get(card['name'], {})
        auth = card['auth']
        price = card['price']
        video.append(dict(provider='card:'+card['name'], name=info.get('label', card['name']),
                          key_page=info.get('keys'), set=[auth[k] for k in ('env', 'secret_env') if k in auth],
                          shortest_clip_seconds=min(card['capabilities']['durations']),
                          first_and_last_frame=card['capabilities']['flf'],
                          billed=f"per {price['unit']} in {price['currency']}",
                          free_key_check='check' in info, note=info.get('note')))
    image = [dict(provider=k, name=v['label'], key_page=v['keys'], set=[v['env']], free_key_check=True,
                  needs=['the exact model ID', 'your price for one image in USD']) for k, v in IMAGE.items()]
    out = dict(routes=ROUTES, video=dict(host='host', key=video, local='wan'),
               image=dict(host='host', key=image, local='flux'))
    if skill == 'world-city':
        out['image'] = dict(host='host', note='World City takes one photographic keyframe per shot as a file. '
                            'Make them with your agent\'s own image tool, or supply pictures the user owns.')
    return out


def step(kind, route):
    """The next thing to do for one kind of model, with the words to use."""
    if not route:
        return dict(next='ask_route', say=f'No {kind} route is set up yet. Explain the three routes and ask the '
                    'user which one they want.', rule=RULE)
    if route['route'] in ('host', 'local') or route.get('state') == 'ready':
        return dict(next='ready')
    provider = route['provider']
    names = env_names(kind, provider)
    missing = [n for n in names if not env_set(n)]
    page = (IMAGE[provider] if kind == 'image' else VIDEO.get(provider[5:], {})).get('keys')
    if missing:
        return dict(next='set_key', page=page, set=missing,
                    say=f"Create a key at {page or 'the provider console'}. "+' '.join(
                        SET_KEY.format(name=n) for n in missing), rule=RULE)
    if route.get('state') == 'chosen':
        return dict(next='check_key', run=f'setup check {kind}')
    if kind == 'video':
        return dict(next='trial', run='setup trial',
                    say='Show the user the trial price and where the picture is sent, and wait for a clear yes.')
    return dict(next='ready')


def status(skill=None):
    routes = read()
    kinds = {}
    for kind in KINDS:
        route = routes.get(kind)
        kinds[kind] = dict(route=route, **step(kind, route))
    blocked = [k for k, v in kinds.items() if v['next'] != 'ready']
    present = sorted({n for card in offers()['video']['key'] for n in card['set'] if env_set(n)} |
                     {v['env'] for v in IMAGE.values() if env_set(v['env'])})
    return dict(ready=not blocked, blocked=blocked, kinds=kinds, rule=RULE,
                keys_present=present, keys_present_note='A key being present is not a choice of provider.',
                offers=offers(skill) if blocked else None)


def choose(kind, route, provider=None, *, model=None, rate=None, resolution=None, user_chose=False):
    need(kind in KINDS and route in ROUTES, 'Choose image or video, and host, key or local.')
    routes = read()
    today = datetime.date.today().isoformat()
    if route == 'host':
        record = dict(route='host', provider='host', state='ready', chosen=today)
    elif route == 'local':
        ready, missing = local_ready(kind)
        need(ready, 'The local route is not available on this machine. '+' '.join(missing))
        record = dict(route='local', provider=LOCAL[kind][0], state='ready', chosen=today)
    else:
        need(user_chose, 'A paid service is the user\'s choice. Ask which provider they want, then run this again '
             'with --user-chose once they have named it.')
        if kind == 'video':
            need(isinstance(provider, str) and provider.startswith('card:'), 'Name a provider card, for example '
                 'card:minimax-h3-global. Run setup routes for the list.')
            card = load(provider[5:])
            need(card['kind'] == 'http', 'Use the local route for local Wan.')
            info = quote(card, min(card['capabilities']['durations']), rate, resolution)
            record = dict(route='key', provider=provider, rate=info['rate'], resolution=info['resolution'],
                          unit=info['unit'], currency=info['currency'], state='chosen', chosen=today)
        else:
            need(provider in IMAGE, 'Choose gpt, banana or seedream. Run setup routes for the list.')
            from decimal import Decimal, InvalidOperation
            try:
                price = Decimal(str(rate))
            except InvalidOperation:
                price = Decimal('NaN')
            need(price.is_finite() and 0 < price <= 10000, 'Give the user\'s current price for one image in USD '
                 'with --rate.')
            need(isinstance(model, str) and 2 <= len(model) <= 100 and
                 all(c.isalnum() or c in '._-' for c in model), 'Give the exact image model ID with --model.')
            record = dict(route='key', provider=provider, model=model, rate=str(price), unit='image',
                          currency='USD', state='chosen', chosen=today)
    routes[kind] = record
    write(routes)
    return record


def check(kind, transport=probe):
    routes = read()
    route = routes.get(kind)
    need(route and route['route'] == 'key', f'Choose a key route for {kind} first.')
    missing = [n for n in env_names(kind, route['provider']) if not env_set(n)]
    need(not missing, 'Not set in this environment: '+', '.join(missing)+'. '+SET_KEY.format(name=missing[0])
         if missing else '')
    result = key_check(kind, route['provider'], transport)
    need(result != 'refused', 'The provider refused this key. Check that it was copied whole, that it belongs to '
         'this provider and region, and that the account is active. Then set it again.')
    # An image route has no separate trial: its first paid job is one image, quoted on its own.
    route.update(state='ready' if kind == 'image' else 'key_ok', key_check=result)
    write(routes)
    words = dict(accepted='The provider accepted the key. This check was free.',
                 none='This provider has no free key check. The trial clip is the check.',
                 unclear='The free check gave no clear answer. The trial clip is the real check.')
    return dict(kind=kind, provider=route['provider'], key_check=result, say=words[result], state=route['state'])


def test_frame(dest):
    """A plain original picture for the trial, so no user content is needed."""
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (1280, 720))
    draw = ImageDraw.Draw(image)
    for y in range(720):
        mix = y/719
        draw.line([(0, y), (1280, y)], fill=(int(214-70*mix), int(226-60*mix), int(236-30*mix)))
    draw.rectangle([0, 520, 1280, 720], fill=(176, 150, 118))
    draw.ellipse([330, 400, 470, 540], fill=(196, 62, 44))
    draw.ellipse([360, 425, 410, 470], fill=(226, 110, 88))
    image.save(dest)
    return dest


PROMPT = 'The red ball rolls slowly to the right across the floor. Locked camera. Nothing else appears.'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def trial(folder, frame=None, approve=None, runner=execute):
    """Quote, then after consent run, the cheapest clip the chosen video provider sells."""
    from .cli import decoded
    routes = read()
    route = routes.get('video')
    need(route and route['route'] == 'key', 'Choose a key route for video first.')
    need(route.get('state') in ('key_ok', 'ready'), 'Check the key first: setup check video.')
    card = load(route['provider'][5:])
    info = quote(card, min(card['capabilities']['durations']), route['rate'], route['resolution'])
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frame = Path(frame) if frame else (folder/'setup-frame.png')
    if not frame.is_file():
        test_frame(frame)
    out = folder/'setup-trial.mp4'
    request = dict(config=info, first=sha(frame), prompt=hashlib.sha256(PROMPT.encode()).hexdigest(),
                   out=str(out.resolve()))
    token = digest(request)[:24]
    offer = dict(provider=route['provider'], model=info['model'], seconds=info['seconds'],
                 resolution=info['resolution'], price=info['estimate'], currency=info['currency'],
                 sends=dict(picture=str(frame), prompt=PROMPT, to=[info['base_url']]),
                 downloads_from=info['media_hosts'], approval=token,
                 say=f"One trial clip of {info['seconds']} s costs {info['estimate']} {info['currency']} at the "
                     'rate you gave. It sends the test picture and one line of text to the provider. '
                     'Shall I run it?')
    if approve is None:
        return offer
    need(approve == token, 'The quote changed or the approval is missing. Show the new quote and ask again.')
    need(not out.exists(), 'A trial clip already exists in this folder. Use a fresh folder.')
    receipt = folder/'setup-trial.json'
    need(not receipt.exists(), 'A trial was already sent from this folder and its result is unknown. Check the '
         'provider\'s history and billing first. Then use a fresh folder.')
    with receipt.open('x', encoding='utf-8') as f:
        json.dump(dict(state='submitted', approval=token), f)
    runner(card, info, frame, out, PROMPT)
    decoded(out, info['seconds'])
    receipt.write_text(json.dumps(dict(state='decoded', approval=token, sha256=sha(out))), encoding='utf-8')
    route.update(state='ready', trial=dict(seconds=info['seconds'], price=info['estimate'],
                                           currency=info['currency'], sha256=sha(out)))
    write(routes)
    return dict(state='ready', clip=str(out), price=info['estimate'], currency=info['currency'],
                say='The trial clip decoded. Play it, then go on to the plan and the full quote.')


def forget(kind):
    routes = read()
    routes.pop(kind, None)
    write(routes)
    return dict(kind=kind, state='cleared')


def resolve(kind):
    """The saved route for planning: a dict, or None when nothing is set up.

    Raises CardError when a route was chosen but its setup is not finished.
    """
    route = read().get(kind)
    if not route:
        return None
    need(route.get('state') == 'ready', f"The {kind} route {route.get('provider')} was chosen but setup is not "
         'finished. Run `python3 -B scripts/provider.py setup status` and follow its next step.')
    return route


def stop(kind):
    """The message a skill prints when it cannot go on without a model."""
    return (f'No {kind} route is set up, so nothing can be planned or quoted yet. Stop here and set one up with '
            'the user: run `python3 -B scripts/provider.py setup status` and follow its next step. There are '
            'three routes: your agent\'s own generator, an API key from a listed provider, or the user\'s own '
            'GPU. Do not pick a paid service for the user.')


def main(argv=None):
    cli = argparse.ArgumentParser(prog='provider.py setup', description=__doc__.split('\n')[0])
    subs = cli.add_subparsers(dest='cmd', required=True)
    s = subs.add_parser('status', help='What is set up, what is missing and the next step.')
    s.add_argument('--skill')
    r = subs.add_parser('routes', help='The three routes and every listed provider.')
    r.add_argument('--skill')
    c = subs.add_parser('choose', help='Record the route the user chose.')
    c.add_argument('kind', choices=KINDS)
    c.add_argument('route', choices=sorted(ROUTES))
    c.add_argument('--provider')
    c.add_argument('--model')
    c.add_argument('--rate')
    c.add_argument('--resolution')
    c.add_argument('--user-chose', action='store_true', help='The user named this paid provider themselves.')
    k = subs.add_parser('check', help='Confirm the key is set and, where the provider allows, accepted.')
    k.add_argument('kind', choices=KINDS)
    t = subs.add_parser('trial', help='Quote one cheapest clip; run it with --approve after the user agrees.')
    t.add_argument('folder', type=Path)
    t.add_argument('--frame', type=Path)
    t.add_argument('--approve')
    f = subs.add_parser('forget', help='Clear a route to choose again.')
    f.add_argument('kind', choices=KINDS)
    a = cli.parse_args(argv)
    if a.cmd == 'status':
        result = status(a.skill)
    elif a.cmd == 'routes':
        result = dict(offers(a.skill), rule=RULE)
    elif a.cmd == 'choose':
        result = choose(a.kind, a.route, a.provider, model=a.model, rate=a.rate, resolution=a.resolution,
                        user_chose=a.user_chose)
    elif a.cmd == 'check':
        result = check(a.kind)
    elif a.cmd == 'trial':
        result = trial(a.folder, a.frame, a.approve)
    else:
        result = forget(a.kind)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def entry(argv=None):
    try:
        main(argv)
    except CardError as e:
        sys.exit(str(e))
    except Exception:
        sys.exit('Setup stopped. Nothing was changed. Check the command and try again.')
