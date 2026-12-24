"""Declarative video jobs. Only provider metadata and the approved request shape persist."""
from pathlib import Path
from decimal import Decimal
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
LIMIT = 96 * 1024 * 1024
FIELDS = {'model','first_frame','last_frame','prompt','negative','guide','seconds','seconds_text',
          'seed','aspect','ratio','resolution','audio','id','frame'}
NAME = r'[a-z][a-z0-9-]{1,48}'


class CardError(ValueError):
    pass


def need(ok, message='Invalid provider card.'):
    if not ok:
        raise CardError(message)


def digest(obj):
    raw=json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()


def host_ok(host):
    need(isinstance(host,str) and len(host)<254 and host.isascii() and
         all(re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',s) for s in host.split('.'))
         and '.' in host and host.rsplit('.',1)[1].isalpha(), 'Invalid host.')


def endpoint(url, allowed):
    need(isinstance(url,str) and len(url)<=8192 and url.isascii() and url.startswith('https://')
         and all(32<ord(x)<127 and x!=chr(92) for x in url), 'Invalid URL.')
    u=urlsplit(url)
    need(u.hostname in allowed and u.netloc==u.hostname and not u.fragment, 'Undeclared host or port.')
    host_ok(u.hostname)
    return u


def send(method,url,headers,data=None,raw=False):
    """One HTTPS hop. Resolve once, reject nonpublic addresses and verify TLS against the original host."""
    u=urlsplit(url)
    records=socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)
    need(records and all(ipaddress.ip_address(r[4][0]).is_global and
                         not ipaddress.ip_address(r[4][0]).is_multicast for r in records),
         'Provider returned a nonpublic address.')
    client=http.client.HTTPSConnection(u.hostname,timeout=90)
    sock=socket.create_connection((records[0][4][0],443),timeout=90)
    try:
        client.sock=ssl.create_default_context().wrap_socket(sock,server_hostname=u.hostname)
        path=(u.path or '/')+('?' + u.query if u.query else '')
        body=None if data is None else json.dumps(data,allow_nan=False).encode()
        if body:
            headers={**headers,'Content-Type':'application/json'}
        client.request(method,path,body,headers)
        response=client.getresponse()
        need(200<=response.status<300,'Provider rejected the request. Check billing before retry.')
        result=response.read(LIMIT+1)
        need(len(result)<=LIMIT, 'Response too large.')
        return result if raw else json.loads(result)
    finally:
        client.close()
        sock.close()


def validate(card, custom=False):
    from jsonschema import Draft202012Validator
    validator=Draft202012Validator(json.loads((ROOT/'schema.json').read_text()))
    need(validator.is_valid(card),'Card schema validation failed.')
    need(re.fullmatch(NAME,card['name']) and re.fullmatch('[A-Za-z0-9._/-]{2,100}',card['model']))
    need('..' not in card['model'] and '//' not in card['model'])
    need(not re.search('(?i)^sk-|[A-Za-z0-9]{30,}',card['model']))
    price=card['price']['rate']
    need(price is None or math.isfinite(price))
    if card['kind']=='wan':
        need(not custom and card['name']=='wan' and price==0)
        return card
    need(price is None or price>0, 'A remote unit price must be positive.')
    base=card['base_url']
    host_ok(base[8:])
    need(not base.endswith(('\n','\r')))
    for h in card.get('media_hosts',[]): host_ok(h)
    need(card['result_type']=='base64' or card.get('media_hosts'))
    auth=card['auth']
    if custom:
        for key in ('env','secret_env'):
            if key in auth:
                need(re.fullmatch('CS_VIDEO_[A-Z][A-Z0-9_]{1,50}',auth[key]),
                     'Use a dedicated CS_VIDEO_ environment name for a new card.')
    if custom:
        need(all('{project}' not in card[k]['path'] for k in ('submit','poll','result','upload') if k in card))
    need(('sign' in auth)==('secret_env' in auth))
    fields=set()

    def walk(value):
        if isinstance(value,dict):
            for k,v in value.items():
                need(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*',k) or k=='$when')
                need(not re.search(r'key|secret|authorization|password|credential|token|cookie|signature',k,re.I),
                     'Secrets belong in authentication headers only.')
                walk(v)
        elif isinstance(value,list):
            for v in value: walk(v)
        elif isinstance(value,str):
            if value.startswith('$'):
                need(value[1:] in FIELDS)
                fields.add(value)
            else:
                need(re.fullmatch(r'[a-zA-Z0-9_ .:/+-]{0,64}',value) and '://' not in value
                     and not re.search(r'(?i)bearer |sk-|[a-z0-9_-]{36,}',value))
        else:
            need(value is None or type(value) in (bool,int,float) and math.isfinite(value))

    for stage in ('submit','poll','result','upload'):
        if stage not in card: continue
        part=card[stage]
        need((part['method']=='POST')==('body' in part))
        need('..' not in part['path'] and '//' not in part['path'] and
             re.fullmatch(r'/([A-Za-z0-9_./:-]|\{(id|model|project)\})+',part['path']))
        if 'id_query' in part:
            key=part['id_query']
            need(part['method']=='GET' and '{id}' not in part['path'])
            need(re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',key) and
                 not re.search('key|secret|auth|password|credential|token|cookie|signature',key,re.I))
        if 'id_from_poll' in part:
            need('id_query' in part or '{id}' in part['path'] or '$id' in json.dumps(part.get('body')))
        walk(part.get('body'))
    need('$id' not in json.dumps(card['submit']))
    need('$first_frame' in json.dumps(card['submit'].get('body')))
    sync=card.get('mode')=='sync'
    need(card['submit']['method']=='POST' and (sync or card['submit'].get('extract')))
    need(not sync or not card['submit'].get('extract'))
    need('$first_frame' in fields and ('$prompt' in fields or '$guide' in fields))
    need(('$last_frame' in fields)==card['capabilities']['flf'])
    need(('$seed' in fields)==card['capabilities']['seed'])
    need(card['frame_format']!='upload' or ('$frame' in fields and card['upload'].get('extract')))
    groups=[set(card['states'][k]) for k in ('pending','failure','success')]
    need(sum(map(len,groups))==len(set.union(*groups)), 'Ambiguous state mapping.')
    return card


def store():
    return Path.home()/'.creatorskills/providers'


def load(name):
    need(re.fullmatch(NAME,name))
    path=ROOT/'cards'/(name+'.json')
    custom=not path.is_file()
    if custom: path=store()/(name+'.json')
    need(path.is_file() and not path.is_symlink() and path.stat().st_size<=65536,'Unknown provider card.')
    c=validate(json.loads(path.read_text(encoding='utf-8')),custom)
    need(c['name']==name)
    return c


def quote(card,seconds,rate=None,resolution=None,tail=False,audio=False):
    need(type(tail) is bool and type(audio) is bool)
    cap=card['capabilities']
    need(not tail or cap['flf'],'Ending frames are unsupported.')
    need(not audio or cap['audio'],'Audio is unsupported.')
    resolution=resolution or cap['resolutions'][0]
    need(resolution in cap['resolutions'],'Unsupported resolution.')
    valid=[s for s in cap['durations'] if s>=seconds]
    need(valid and seconds>0,'No supported clip long enough for this cut.')
    duration=min(valid)
    p=card['price']
    cost=p['rate'] if rate is None else rate
    need(cost is not None,'Enter the current account unit price before rendering.')
    rate=Decimal(str(cost))
    need(rate.is_finite() and rate.as_tuple().exponent>=-8 and
         (rate==0 if card['kind']=='wan' else 0<rate<=9999),'Invalid card price.')
    amount=rate*Decimal(str(duration)) if p['unit']=='second' else rate
    return dict(name=card['name'],model=card['model'],card_sha=digest(card),seconds=duration,
                resolution=resolution,first_last=tail,audio=audio,seed_control=cap['seed'],
                rate=str(rate),unit=p['unit'],currency=p['currency'],estimate=str(amount),
                base_url=card.get('base_url'),media_hosts=card.get('media_hosts',[]),
                credential=card.get('auth',{}).get('env'),frame_format=card.get('frame_format'))


def get(obj,path):
    """Dotted path; '*' takes the first list item where the rest of the path resolves."""
    fields=path.split('.')
    for i,field in enumerate(fields):
        if field=='*':
            need(isinstance(obj,list))
            rest='.'.join(fields[i+1:])
            for item in obj:
                try:
                    found=get(item,rest) if rest else item
                except (KeyError,IndexError,TypeError,ValueError,CardError):
                    continue
                if found not in (None,''):
                    return found
            raise KeyError(path)
        obj=obj[int(field)] if isinstance(obj,list) else obj[field]
    return obj


def identifier(value):
    need(type(value) in (int,str))
    value=str(value)
    need(re.fullmatch('[a-zA-Z0-9./_-]{1,512}',value) and '..' not in value)
    return value


def render(value,args):
    if isinstance(value,str) and value.startswith('$'):
        return args[value[1:]]
    if isinstance(value,dict):
        return {k:render(v,args) for k,v in value.items() if k!='$when'
                and not (v=='$last_frame' and not args['last_frame'])}
    if isinstance(value,list):
        return [render(v,args) for v in value if not isinstance(v,dict) or '$when' not in v
                or args.get(v['$when'])]
    return value


def env(name):
    v=os.getenv(name)
    need(v and v.isascii() and v.isprintable(), 'Missing or invalid provider environment variable.')
    return v


def headers(c):
    a=c['auth']
    value=env(a['env'])
    if 'sign' in a:
        def enc(data):
            return base64.urlsafe_b64encode(data).rstrip(b'=')
        now=int(time.time())
        token=enc(b'{"alg":"HS256","typ":"JWT"}')+b'.'+enc(json.dumps(
            dict(iss=value,nbf=now-5,exp=now+1800)).encode())
        value=(token+b'.'+enc(hmac.new(env(a['secret_env']).encode(),token,hashlib.sha256).digest())).decode()
    return {**c.get('headers',{}),a['header']:a['format'].format(value)}


def finish(c,result,out,transport):
    media=get(result,c['result_path'])
    if c['result_type']=='base64':
        raw=base64.b64decode(media,validate=True)
    else:
        endpoint(media,c['media_hosts'])
        raw=transport('GET',media,{},None,True)
    need(isinstance(raw,bytes) and len(raw)<=LIMIT and raw[4:8]==b'ftyp','Invalid MP4.')
    with out.open('xb') as f:f.write(raw)
    return out


def execute(c,config,first,out,prompt,negative='',aspect='16:9',seed=0,last=None,
            transport=send,sleep=time.sleep):
    """No request body, credential, response or provider URL is included in an error."""
    try:
        from video_models import keyframe
        need(c['kind']=='wan' or c['base_url']==config.get('base_url'))
        need(config==quote(c,config['seconds'],config['rate'],config['resolution'],bool(last),config['audio']))
        need(aspect in ('16:9','9:16') and not out.exists())
        if c['kind']=='wan':
            from wan_local import WanLocal
            return WanLocal(env('WAN_MODEL_DIR'),out).generate(first,prompt,negative,config['seconds'],aspect,seed)
        base=c['base_url']
        auth=headers(c)
        params=dict(id='',model=c['model'],seconds=config['seconds'],seconds_text=str(config['seconds']),
                    aspect=aspect,ratio='1280:720' if aspect=='16:9' else '720:1280',
                    audio=config['audio'],resolution=config['resolution'],seed=seed,prompt=prompt,
                    guide=prompt+' Avoid '+negative,negative=negative,last_frame=None)

        def call(stage):
            s=c[stage]
            path=s['path']
            if '{project}' in path:
                project=env('GOOGLE_CLOUD_PROJECT')
                need(re.fullmatch(r'[a-zA-Z0-9-]+',project))
                path=path.replace('{project}',project)
            if '{id}' in path or 'id_query' in s:
                need(re.fullmatch(r'[a-zA-Z0-9_-]{1,200}',params['id']))
            if 'id_query' in s:
                path+='?'+s['id_query']+'='+params['id']
            path=path.replace('{model}',params['model']).replace('{id}',params['id'])
            need('..' not in path and '//' not in path)
            url=base+path
            endpoint(url,[base[8:]])
            response=transport(s['method'],url,auth,render(s.get('body'),params))
            return get(response,s['extract']) if 'extract' in s else response

        def image(file):
            data=keyframe(file,aspect)
            if c['frame_format']=='base64':return data
            uri='data:image/jpeg;base64,'+data
            if c['frame_format']=='data_uri':return uri
            params['frame']=uri
            url=call('upload')
            endpoint(url,c['media_hosts'])
            return url

        params['first_frame']=image(first)
        if last:params['last_frame']=image(last)
        states=c['states']
        if c.get('mode')=='sync':
            result=call('submit')
            need('error' not in result)
            need(get(result,states['path']) in states['success'],'Job failed or returned an unknown state.')
            return finish(c,result,out,transport)
        params['id']=identifier(call('submit'))
        for _ in range(180):
            result=call('poll')
            need('error' not in result)
            if states['path']=='done' and 'done' not in result:
                state=False
            else:
                state=get(result,states['path'])
            if state in states['success']:break
            need(state in states['pending'],'Job failed or returned an unknown state.')
            sleep(5)
        else:raise CardError('Reconcile the pending request before retrying.')
        if 'result' in c:
            if 'id_from_poll' in c['result']:
                params['id']=identifier(get(result,c['result']['id_from_poll']))
            result=call('result')
        return finish(c,result,out,transport)
    except Exception:
        raise CardError('Video job stopped. Check the account and reconcile before retry.') from None
