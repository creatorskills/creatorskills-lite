"""A local, approval-bound queue. Work inside a new project directory per brief."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import os
import sys

import needs
if __name__=='__main__' and needs.report():
    sys.exit(needs.report())

from direct import plan, text, require, InputError, CHECKS, MOTION_CHECKS
from engines import animate, still
from finish import export
from frame_review import inspect, verify
import checks

def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    tmp = path.with_suffix('.writing')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    os.replace(tmp, path)


@contextmanager
def exclusive(root):
    lock = root/'.craft-lock'
    lock.mkdir()
    try:
        yield
    finally:
        lock.rmdir()


def jobs(p):
    items = {'master':dict(prompt=p['master'],seed=p['seed'],price=p['master_price'])}
    for s in p['shots']:
        n = str(s['number'])
        items['key'+n] = dict(prompt=s['image_prompt'],seed=s['seed'],price=s['image_price'])
        items['clip'+n] = dict(prompt=s['motion'],seed=s['seed']+1,price=s['video_price'],
                              seconds=s['seconds'],negative=s['negative'],first='key'+n,
                              last=None)
        if p.get('separate_transitions'):
            items['bridge'+n] = dict(prompt=s['bridge'],seed=s['seed']+10001,price=s['video_price'],
                                    seconds=s['seconds'],negative=s['negative'],
                                    first='clip'+n,last='clip'+str(s['next']))
    return items


def quote(p,q):
    require(q['story']==digest(p), 'The storyboard changed. Start a new project.')
    items = jobs(p)
    history = q['takes']
    states = {k:history[k][-1]['state'] if history.get(k) else 'new' for k in items}
    pending = [k for k,v in states.items() if v not in ('new','accepted','revised')]
    for key,state in states.items():
        if key.startswith(('clip','bridge')) and state=='accepted' and missing_observations(p,q,key):
            pending.append(key)
    stopped = [stop_report(p,q,k,items[k]) for k,v in states.items() if v=='rejected' and retakes_left(p,q,k)<=0]
    scope, selection = ('stopped' if stopped else 'blocked'), []
    if not pending:
        first = ['key1','key2'] if p['video']['first_last'] else ['key1']
        stages = [('master',['master']),('trial-keys',first),('trial',['clip1']),
                  ('batch-keys',[k for k in items if k.startswith('key')]),
                  ('batch',[k for k in items if k.startswith('clip')]),
                  ('bridges',[k for k in items if k.startswith('bridge')])]
        for kind, keys in stages:
            selection = [k for k in keys if states[k]!='accepted']
            if selection:
                scope = kind
                break
        else:
            scope = 'done'
    proposal = {}
    for name in selection:
        job = items[name]
        if states[name]=='revised':
            job.update(history[name][-1]['revision'])
        proposal[name] = job
    total = sum(Decimal(v['price']) for v in proposal.values())
    worst = sum(Decimal(v['price'])*max(1,retakes_left(p,q,k)+(not history.get(k))) for k,v in proposal.items())
    return dict(scope=scope, pending=pending, states=states, proposed=proposal,
                currency=p['currency'],estimate=str(total), initial_project=p['full_price'],
                # Automatic checks may remake a failed take. This is the most this stage can cost.
                worst_case=str(worst), retake_limit=p.get('retake_limit',0),
                retakes_used={k:max(0,len(v)-1) for k,v in history.items() if len(v)>1},
                worst_case_project=p.get('worst_case_price',p['full_price']), stopped=stopped,
                price={key:job['price'] for key,job in items.items()},
                image=p['image'], video=p['video'],
                approval=digest([p,q,proposal])[:24] if proposal else None)


def retakes_left(p,q,name):
    """How many more times this job may be remade."""
    used = max(0,len(q['takes'].get(name,[]))-1)
    return p.get('retake_limit',0)+q.get('extra_retakes',{}).get(name,0)-used


def stop_report(p,q,name,job):
    """Say exactly what failed and what the user can do, once a job has used its retakes."""
    history = q['takes'][name]
    last = history[-1]
    failed = [f['reason'] for f in last.get('auto',[])] or [last.get('note','Rejected in review.')]
    kind = 'clip' if name.startswith(('clip','bridge')) else 'still'
    options = [f"Allow one more retake of {name} at {job['price']} {p['currency']}: "
               f"`craft.py FOLDER allow {name} 1`, then quote again."]
    if kind=='clip':
        options.append('Change the keyframe it starts from: reject that key in review, revise it, and remake it.')
        options.append('Switch the video route with `provider.py setup`, then start a new project folder.')
    options.append('Simplify the shot: start a new project with a plainer action or a different world.')
    return dict(id=name,attempts=len(history),failed=failed,
                say=f"{name} failed {len(history)} times and has used its retakes. Last failure: {failed[0]}",
                options=options)


def clip_checks(p,name):
    if p.get('separate_transitions'):
        if name.startswith('clip'):
            return MOTION_CHECKS[:1]
        return MOTION_CHECKS[1:] if name=='bridge'+str(len(p['shots'])) else MOTION_CHECKS[1:2]
    return MOTION_CHECKS if name=='clip'+str(len(p['shots'])) else MOTION_CHECKS[:2]


def missing_observations(p,q,name):
    take=q['takes'][name][-1]
    return [key for key in clip_checks(p,name)
            if take.get('checks',{}).get(key) is not True or not take.get('observations',{}).get(key)]


def checked(root,q,key):
    r = q['takes'][key][-1]
    file = root/r['file']
    require(r['state']=='accepted' and sha(file)==r['sha256'], 'Reviewed input changed.')
    if key.startswith(('clip','bridge')):
        verify(root,r,require)
    return file


def boundary(source, last, dest):
    import cv2 as cv
    reader = cv.VideoCapture(str(source))
    try:
        ok, frame = reader.read()
        require(ok,'Unreadable transition source.')
        if last:
            while True:
                ok, image = reader.read()
                if not ok:
                    break
                frame = image
        require(cv.imwrite(str(dest),frame),'Cannot save transition endpoint.')
        return dest
    finally:
        reader.release()


def timeline(root,p,q):
    segments = []
    for shot in p['shots']:
        n = str(shot['number'])
        segments.append(checked(root,q,'clip'+n))
        if p.get('separate_transitions'):
            name = 'bridge'+n
            info = q['takes'][name][-1]
            for ref in ('first','last'):
                require(info['inputs'][ref]==sha(checked(root,q,info[ref])),
                        'Source take changed. Reject and regenerate the affected bridge.')
            segments.append(checked(root,q,name))
    return segments


def handoff(root,name,args,job,p,q):
    """Write the exact inputs for the user's own generator. attach imports the result."""
    folder = root/'handoff'/name
    folder.mkdir(parents=True, exist_ok=True)
    refs = []
    if name!='master':
        refs.append(('master.png', checked(root,q,'master')))
    for ref in ('first','last'):
        if args.get(ref):
            refs.append((ref+'.png', args[ref]))
    for label, src in refs:
        # run() already turned bridge endpoints into the real boundary frames.
        (folder/label).write_bytes(src.read_bytes())
    brief = dict(id=name, prompt=job['prompt'], negative=job.get('negative',''),
                 seconds=job.get('seconds'), aspect='16:9', references=[r for r,_ in refs],
                 rules=['Use first.png as the opening frame and last.png as the closing frame when present.',
                        'master.png is the character. Draw this same individual: the same head-to-body ratio, face, '
                        'eyes, limb length, silhouette and mark. Never copy its layout, plain background or surface.',
                        'Return one file. The queue measures length, frames and motion itself.'])
    (folder/'brief.json').write_text(json.dumps(brief,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return str(folder.relative_to(root))


def attach(root,p,q,name,source):
    require(name in q['takes'],'Unknown take.')
    item = q['takes'][name][-1]
    require(item['state']=='submitted' and item.get('handoff'),'Attach only to a handed-off job.')
    source = Path(source)
    require(source.is_file() and source.stat().st_size>0,'Give the generated file.')
    video = name.startswith(('clip','bridge'))
    require(source.suffix.lower()==('.mp4' if video else '.png'),'Use mp4 for clips and png for stills.')
    dest = root/item['file']
    dest.write_bytes(source.read_bytes())
    item.update(sha256=sha(dest))
    if video:
        return examine(p,q,name,dest)
    item.update(state='review')
    return []


def examine(p,q,name,dest):
    """Measure a new clip and apply the automatic checks. Returns the failures."""
    item = q['takes'][name][-1]
    colour = None
    if (p.get('track') or {}).get('anchor'):
        import edit
        colour = edit.colour_of(p['track']['anchor'])
    detect, seen = checks.watcher(colour) if colour else (None, None)
    item.update(inspect(dest,0,require,detect))
    failed = checks.judge(item,item['seconds'],checks.mark_share(seen) if colour else None)
    if not failed:
        item.update(state='review')
        return []
    names = {checks.REVIEW[f['check']] for f in failed if f['check'] in checks.REVIEW}
    item.update(state='rejected',verdict='rejected',auto=failed,
                note='Automatic check: '+' '.join(f['reason'] for f in failed),
                checks={k:k not in names for k in CHECKS+clip_checks(p,name)})
    if retakes_left(p,q,name)>0:
        extra = checks.direction(failed,p['anchor'])
        prompt = item['prompt'] if not extra or extra in item['prompt'] else item['prompt']+' '+extra
        item.update(state='revised',revision=dict(prompt=prompt,seed=(item['seed']+7919)%(2**31-1)))
    return failed


def run(root,p,q,token):
    price = quote(p,q)
    require(token and token==price['approval'], 'No matching approval. Get a new quote.')
    for name,job in price['proposed'].items():
        history = q['takes'].setdefault(name,[])
        video = name.startswith(('clip','bridge'))
        while True:
            dest = root/(f'{name}-{len(history)+1}'+('.mp4' if video else '.png'))
            require(not dest.exists(), 'Target exists.')
            args = dict(job)
            inputs = {}
            for ref in ('first','last'):
                if args.get(ref):
                    args[ref] = checked(root,q,args[ref])
                    inputs[ref] = sha(args[ref])
                    if name.startswith('bridge'):
                        args[ref] = boundary(args[ref],ref=='first',root/(dest.stem+'-'+ref+'.png'))
                        inputs[ref+'_frame'] = sha(args[ref])
            if name!='master':
                inputs['master'] = sha(checked(root,q,'master'))
            item = dict(job, state='submitted', file=dest.name, approval=token, inputs=inputs)
            history.append(item)
            save(root/'qa.json',q)
            spec = p['video'] if video else p['image']
            if spec['provider']=='host':
                item.update(handoff=handoff(root,name,args,job,p,q))
                save(root/'qa.json',q)
                break
            if video:
                animate(p['video'],args,dest)
                item.update(sha256=sha(dest))
                failed = examine(p,q,name,dest)
                save(root/'qa.json',q)
                if not failed:
                    break
                # Bounded rework: remake with the corrected direction, inside the cost the quote showed.
                require(item['state']=='revised', stop_report(p,q,name,job)['say']+
                        ' Run quote to see the options.')
                job = dict(job, **item['revision'])
                continue
            ref = name!='master' and p['image']['master_reference']
            still(p['image'],job['prompt'],job['seed'],dest,
                  master=checked(root,q,'master') if ref else None)
            item.update(state='review',sha256=sha(dest))
            save(root/'qa.json',q)
            break


def decide(root,p,q,name,action,note,*,cycle=None,handoff=None,loop=None,change_at=None):
    require(name in q['takes'],'Unknown take.')
    item = q['takes'][name][-1]
    require(note.strip() and len(note)<=1200, 'Record the visual checks or reconciliation evidence.')
    if action=='resolve':
        require(item['state']=='submitted','Only reconcile an interrupted request.')
        item.update(state='rejected',reconciliation=note,verdict='unfulfilled')
    else:
        video=name.startswith(('clip','bridge'))
        require(item['state']=='review' or (video and item['state']=='accepted'),
                'Take is not pending review.')
        f = root/item['file']
        require(sha(f)==item['sha256'],'Output changed before review.')
        if video:
            if action=='accept':
                verify(root,item,require)
        failed = set() if action=='accept' else set(action.split(','))
        extra=clip_checks(p,name) if video else ()
        require(failed <= set(CHECKS+extra),'List failed checks with commas.')
        observations={}
        if video and not failed:
            values=dict(motion_cycle=cycle,physical_transition=handoff,loop_closure=loop)
            for key in extra:
                require(values[key],f'Give a visual observation for {key}.')
                observations[key]=text(values[key])
        if video:
            item['observations']=observations
            if change_at is not None and not failed:
                require(0<=change_at<=item['frame_count']/item['fps'],
                        'Give the moment of the material change in seconds from the start of this take.')
                item['change_at']=change_at
        item.update(state='rejected' if failed else 'accepted',note=note,
                    verdict='rejected' if failed else 'accepted',
                    checks={k:k not in failed for k in CHECKS+extra})


def allow(p,q,name,count):
    """Grant extra retakes for one job after the user has agreed to the extra cost."""
    require(name in q['takes'], 'Unknown take.')
    require(type(count) is int and 1<=count<=5, 'Allow 1 to 5 more retakes.')
    extra=q.setdefault('extra_retakes',{})
    extra[name]=extra.get(name,0)+count
    item=q['takes'][name][-1]
    if item['state']=='rejected' and item.get('auto'):
        note=checks.direction(item['auto'],p['anchor'])
        prompt=item['prompt'] if not note or note in item['prompt'] else item['prompt']+' '+note
        item.update(state='revised',revision=dict(prompt=prompt,seed=(item['seed']+7919)%(2**31-1)))


def reopen(q,name,note):
    """Send a take that an automatic check rejected to review by eye, when the measurement was wrong."""
    require(name in q['takes'], 'Unknown take.')
    item=q['takes'][name][-1]
    require(item.get('auto') and item['state'] in ('rejected','revised'),
            'Only a take rejected by an automatic check can be reopened.')
    require(note.strip() and len(note)<=1200, 'Say what you saw that the measurement missed.')
    item.pop('revision',None)
    item.update(state='review',override=dict(auto=item.pop('auto'),note=note))


def revise(p,q,name,change):
    require(name in q['takes'], 'Unknown take.')
    item=q['takes'][name][-1]
    require(item['state']=='rejected','Reject the defective take first.')
    require(retakes_left(p,q,name)>0, stop_report(p,q,name,jobs(p)[name])['say']+' Run quote to see the options.')
    prompt=text(change)
    require(prompt not in item['prompt'], 'Give a different visual direction.')
    item.update(state='revised',revision=dict(prompt=item['prompt']+' '+prompt,
                                             seed=(item['seed']+7919)%(2**31-1)))


def main(argv=None):
    cli=argparse.ArgumentParser()
    cli.add_argument('folder',type=Path)
    subs=cli.add_subparsers(dest='cmd',required=True)
    subs.add_parser('plan').add_argument('brief',type=Path)
    subs.add_parser('quote')
    subs.add_parser('run').add_argument('approval')
    v=subs.add_parser('review')
    v.add_argument('id')
    v.add_argument('verdict',help='accept, resolve, or comma-separated failed checks')
    v.add_argument('note')
    v.add_argument('--cycle',help='Visible limb motion with time points.')
    v.add_argument('--handoff',help='Physical contact and the new material it reveals.')
    v.add_argument('--loop',help='How the final shot joins the opening pose.')
    v.add_argument('--change-at',type=float,help='Second in this take at which the new material is complete. '
                   'The music accent lands there. Measured from the picture when omitted.')
    t=subs.add_parser('attach',help='Import a file made by your own generator for a handed-off job.')
    t.add_argument('id')
    t.add_argument('file',type=Path)
    f=subs.add_parser('revise')
    f.add_argument('id')
    f.add_argument('change')
    o=subs.add_parser('reopen',help='Review by eye a take that an automatic check rejected.')
    o.add_argument('id')
    o.add_argument('note')
    g=subs.add_parser('allow',help='Grant more retakes for one job after the user agrees to the cost.')
    g.add_argument('id')
    g.add_argument('count',type=int)
    e=subs.add_parser('export')
    e.add_argument('--timing',choices=['measured','beats'],default='measured',
                   help='measured: every take at its own speed, trimmed and joined by frame difference. '
                        'beats: every world retimed to its planned slot.')
    e.add_argument('--portrait',choices=['follow','fit','crop'],
                   help='follow the mark and prop (default), fit the frame over a soft fill, or crop the centre.')
    e.add_argument('--portrait-width',type=float,
                   help='With fit: fraction of the frame width to keep in portrait (0.32 to 1).')
    e.add_argument('--music',help='auto (regional score), cues, off, or the path of your own audio file.')
    e.add_argument('--no-ramp',action='store_true',help='Do not speed up a slow stretch across a seam.')
    e.add_argument('--no-smooth',action='store_true',help='Do not trim or bridge a seam that jumps.')
    e.add_argument('--no-even',action='store_true',help='Do not bring a slow opening of a world up to its settled pace.')
    a=cli.parse_args(argv)
    root=a.folder.resolve()
    if a.cmd=='plan':
        p=plan(json.loads(a.brief.read_text(encoding='utf-8')))
        root.mkdir(parents=True)
        save(root/'storyboard.json',p)
        save(root/'qa.json',dict(story=digest(p),takes={}))
    require((root/'storyboard.json').is_file(), f'No film is planned in {root.name}. Run plan with a brief first.')
    with exclusive(root):
        p,q=[json.loads((root/name).read_text(encoding='utf-8')) for name in ['storyboard.json','qa.json']]
        status=quote(p,q)
        extra={}
        if a.cmd=='run':
            run(root,p,q,a.approval)
        elif a.cmd=='review':
            decide(root,p,q,a.id,a.verdict,a.note,cycle=a.cycle,handoff=a.handoff,loop=a.loop,
                   change_at=a.change_at)
            save(root/'qa.json',q)
        elif a.cmd=='attach':
            failed=attach(root,p,q,a.id,a.file)
            save(root/'qa.json',q)
            extra['automatic_check']=([f['reason'] for f in failed] or 'passed')
        elif a.cmd=='revise':
            revise(p,q,a.id,a.change)
            save(root/'qa.json',q)
        elif a.cmd=='allow':
            allow(p,q,a.id,a.count)
            save(root/'qa.json',q)
        elif a.cmd=='reopen':
            reopen(q,a.id,a.note)
            save(root/'qa.json',q)
        elif a.cmd=='export':
            require(status['scope']=='done','Finish every review before editing.')
            clips=timeline(root,p,q)
            names=[c.stem.rsplit('-',1)[0] for c in clips]
            changes={n:round(q['takes'][n][-1]['change_at']*24) for n in names if 'change_at' in q['takes'][n][-1]}
            portrait=a.portrait or ('fit' if a.portrait_width is not None else 'follow')
            cut=export(root,p,clips,portrait_width=a.portrait_width,timing=a.timing,portrait=portrait,
                       music=a.music,ramp=not a.no_ramp,smooth=not a.no_smooth,even=not a.no_even,
                       names=names,changes=changes)
            extra['edit']=dict(frames=cut['frames'],seconds=cut['seconds'],music=cut['music'].get('kind'),
                               needs_attention=cut['needs_attention'],report='edit.json')
        print(json.dumps(dict(quote(p,q),**extra),ensure_ascii=False,indent=2))


if __name__=='__main__':
    try:
        main()
    except InputError as exc:
        sys.exit(str(exc))
    except ImportError as exc:
        sys.exit(needs.explain(exc))
    except Exception as exc:
        # The type only: a message could carry a path, a URL or account data.
        sys.exit(f'Operation stopped ({type(exc).__name__}). Check the brief and qa.json. '
                 'Reconcile any submitted job before retry.')
