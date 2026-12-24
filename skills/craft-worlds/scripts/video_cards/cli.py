"""Quote the shortest trial and activate a declarative card after a decoded result."""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import os
import subprocess as sp
import sys
import tempfile
from . import ROOT, CardError, LIMIT, digest, execute, load, need, quote, store, validate


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def decoded(file,seconds):
    meta=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_entries','stream=width,height,duration','-of','json',str(file)],
        stderr=sp.DEVNULL,timeout=45))['streams'][0]
    need(meta['width']>0 and meta['height']>0 and float(meta['duration'])>=seconds-.05)
    sp.run(['ffmpeg','-v','error','-xerror','-i',str(file),'-map','0:v:0','-f','null','-'],
           stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True,timeout=180)


def activate(card):
    validate(card,custom=True)
    for key in ('env','secret_env'):
        if key in card['auth']:
            secret=os.getenv(card['auth'][key])
            need(not secret or secret not in json.dumps(card),'Refusing credentials in a provider card.')
    name=card['name']+'.json'
    need(not (ROOT/'cards'/name).exists())
    root=store()
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=root,delete=False) as tmp:
        json.dump(card,tmp,indent=2)
    try:
        os.link(tmp.name,root/name)
    finally:
        Path(tmp.name).unlink()


def script_job(script,approved_sha,args,out):
    # A script is executable code, never a command in a downloaded provider card.
    need(script.is_absolute() and script.is_file() and not script.is_symlink() and
         script.suffix=='.py' and approved_sha==sha(script),'Explicit script consent required.')
    with tempfile.TemporaryDirectory() as folder:
        reply=sp.run([sys.executable,'-IB',str(script)],cwd=folder,
                     env={'PATH':os.defpath,'HOME':folder},input=json.dumps(args).encode(),
                     stdout=sp.PIPE,stderr=sp.DEVNULL,timeout=900,check=True)
    need(len(reply.stdout)<2*LIMIT)
    raw=base64.b64decode(json.loads(reply.stdout)['mp4_base64'],validate=True)
    need(len(raw)<=LIMIT and raw[4:8]==b'ftyp')
    with out.open('xb') as f:f.write(raw)


def main(argv=None):
    cli=argparse.ArgumentParser()
    cli.add_argument('command',choices=['validate','quote','trial'])
    source=cli.add_mutually_exclusive_group(required=True)
    source.add_argument('--card',type=Path)
    source.add_argument('--preset')
    source.add_argument('--script',type=Path)
    cli.add_argument('--frame',type=Path)
    cli.add_argument('--last',type=Path)
    cli.add_argument('--prompt',default='A single slow camera move. Keep the subject intact.')
    cli.add_argument('--rate')
    cli.add_argument('--resolution')
    cli.add_argument('--script-seconds',type=int)
    cli.add_argument('--allow-script')
    cli.add_argument('--out',type=Path)
    cli.add_argument('--approve')
    a=cli.parse_args(argv)
    if a.script:
        from decimal import Decimal
        need(a.script_seconds and 1<=a.script_seconds<=120 and a.rate is not None)
        rate=Decimal(a.rate)
        need(rate.is_finite() and 0<=rate<=9999 and rate.as_tuple().exponent>=-8)
        info=dict(script_sha=sha(a.script),seconds=a.script_seconds,currency='USD',estimate=str(rate))
        need(a.command!='validate','Validate applies only to declarative cards.')
    else:
        if a.card:
            need(a.card.stat().st_size<=65536)
            c=validate(json.loads(a.card.read_text(encoding='utf-8')),custom=True)
            name=c['name']+'.json'
            need(not (ROOT/'cards'/name).exists() and not (store()/name).exists(),
                 'Choose a fresh user card name.')
        else:
            c=load(a.preset)
        if a.command=='validate':
            print('Valid',c['name'],digest(c))
            return
        info=quote(c,min(c['capabilities']['durations']),a.rate,a.resolution,bool(a.last))
    need(a.frame and a.out and not a.out.exists(),'Use one input image and a fresh output path.')
    request=dict(config=info,first=sha(a.frame),last=sha(a.last) if a.last else None,
                 prompt_sha=hashlib.sha256(a.prompt.encode()).hexdigest(),out=str(a.out.resolve()))
    token=digest(request)
    if a.command=='quote':
        print(json.dumps(dict(info,approval=token),indent=2))
        return
    need(token==a.approve,'Quote changed or approval missing.')
    if a.script:need(a.allow_script==info['script_sha'],'Explicit script consent required.')
    receipt=a.out.with_suffix('.trial.json')
    with receipt.open('x',encoding='utf-8') as f:
        json.dump(dict(state='submitted',approval=token),f)
    if a.script:
        from video_models import keyframe
        def img(path):return 'data:image/jpeg;base64,'+keyframe(path,'16:9')
        script_job(a.script,a.allow_script,dict(first_frame=img(a.frame),last_frame=img(a.last) if a.last else None,
                   prompt=a.prompt,negative='',seconds=info['seconds'],seed=1,aspect='16:9',
                   audio=False,resolution=a.resolution),a.out)
    else:
        execute(c,info,a.frame,a.out,a.prompt,last=a.last)
    decoded(a.out,info['seconds'])
    if a.card: activate(c)
    receipt.write_text(json.dumps(dict(state='decoded',approval=token,sha256=sha(a.out))),encoding='utf-8')
    print('Trial decoded. Inspect the result before a batch.')


def entry():
    if sys.argv[1:2]==['setup']:
        from .setup import entry as guided
        return guided(sys.argv[2:])
    try:
        main()
    except CardError as e:
        sys.exit(str(e))
    except Exception:
        sys.exit('Stopped. Check inputs and any submitted job before retrying.')
