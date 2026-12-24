"""Render two cuts from complete reviewed clips.

The default cut is measured: every take plays at its own speed, held frames are trimmed,
seams are checked and bridged, a lull across a seam is sped up, the loop point is chosen
by frame difference and the portrait cut follows the subject. `beats` keeps the earlier
fixed grid, where every world is retimed to its planned slot.
"""
from pathlib import Path
import json
import os
import subprocess as sp
import tempfile
import wave
import numpy as np
from direct import require


def score(root,p):
    rate=48000
    track=np.zeros(p['frames']*2000)
    rng=np.random.default_rng(p['seed'])
    grid=[]
    cues={s['cue_frame']:s['sound'] for s in p['shots']}
    starts={s['start_frame'] for s in p['shots']}
    t=np.arange(rate//2)/rate
    for i,frame in enumerate(range(0,p['frames'],12)):
        f=(293.66,440,587.33,659.25,880,659.25,493.88,440)[i%8]
        bell = np.sin(2*np.pi*f*t)+0.3*np.sin(2*np.pi*f*2.01*t)
        amp = .22 if frame in starts else .105
        wavelet = amp*bell*np.exp(-9*t)
        if frame in cues:
            name=cues[frame].lower()
            if 'rustle' in name:
                wavelet+=.075*rng.standard_normal(len(t))*np.exp(-11*t)
            else:
                pitch=1350 if 'ping' in name else 420
                wavelet+=.19*np.sin(2*np.pi*pitch*t)*np.exp(-14*t)
        wavelet*=np.minimum(t*200,1)*np.minimum((.5-t)*100,1)
        track[frame*2000:frame*2000+len(t)] = wavelet[:len(track)-frame*2000]
        grid.append(dict(frame=frame,cut=frame in starts,sound=cues.get(frame)))
    (root/'beats.json').write_text(json.dumps(grid,indent=2,ensure_ascii=False),encoding='utf-8')
    pcm=(np.clip(track,-1,1)*32760).astype('<i2')
    with wave.open(str(root/'score.wav'),'wb') as audio:
        audio.setparams((2,2,rate,0,'NONE','NONE'))
        audio.writeframes(np.repeat(pcm,2).tobytes())


def probe(path):
    return json.loads(sp.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(path)]))['streams']


def encode(*args):
    sp.run(['ffmpeg','-nostdin','-v','error',*map(str,args)],check=True)


def framing(w,h,portrait_width=None):
    if w>=h or portrait_width is None:
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
    require(.32<=portrait_width<=1,'Portrait width must be a fraction from 0.32 to 1.')
    # Keep the requested span of source pixels. Fill only the unused area
    # with a dim, defocused copy of the same frame.
    scaled=2*round(w/portrait_width/2)
    return (f"split=2[bg][fg];[bg]scale={w//4}:{h//4}:force_original_aspect_ratio=increase,"
            f"crop={w//4}:{h//4},gblur=sigma=14,eq=brightness=-0.19,scale={w}:{h},setsar=1[matte];"
            f"[fg]scale={scaled}:-2,crop={w}:'min(ih,{h})',setsar=1[subject];"
            "[matte][subject]overlay=(W-w)/2:(H-h)/2:shortest=1,")


def soundtrack(root,p,frames,accents,cuts,music):
    """Write score.wav and beats.json for a film of this many frames. Returns the music report."""
    import music as scores
    seconds=frames/24
    choice=music or p.get('music','auto')
    cues=[(f/24,sound) for f,sound in accents]
    grid=[dict(frame=f,cut=True,sound=None) for f in cuts]
    grid+=[dict(frame=f,cut=False,accent=True,sound=sound) for f,sound in accents]
    grid.sort(key=lambda b:(b['frame'],not b['cut']))
    (root/'beats.json').write_text(json.dumps(grid,indent=2,ensure_ascii=False),encoding='utf-8')
    wav=root/'score.wav'
    if choice=='auto' and p['region'] not in scores.REGIONS:
        choice='cues'
    if choice=='auto':
        mix,report=scores.compose(p['region'],seconds,[t for t,_ in cues],p['seed'],cues)
        scores.write_wav(wav,mix)
        report['measured']=scores.measure(wav)
    elif choice=='off':
        scores.write_wav(wav,np.zeros((frames*2000,2)))
        report=dict(kind='off',seconds=round(seconds,4))
    elif choice=='cues':
        rng=np.random.default_rng(p['seed'])
        tape=scores.Tape(seconds,p['seed'])
        tick=scores.metal(587.33,.5,rng,rings=(.25,.12,.06,.03),click=0)
        for f in range(0,frames,12):
            tape.add('pulse',f/24,tick,.5 if f in cuts else .24,0,.1)
        for t,sound in cues:
            tape.add('cue',t,scores.cue(sound,rng),.5,.1,.2)
        mix,levels=scores.master(tape.render(1.2))
        scores.write_wav(wav,mix)
        report=dict(kind='cues',seconds=round(seconds,4),measured=scores.measure(wav),**levels)
    else:
        source=Path(choice).expanduser()
        require(source.is_file(),'Music file not found. Give a path to an audio file, or use auto, cues or off.')
        report=scores.conform(source,seconds,wav,require)
    return report


def mux(video,audio,dest,trim=0.0):
    encode('-y','-i',video,'-i',audio,'-map','0:v:0','-map','1:a:0','-c:v','copy',
           *(['-af',f'volume=-{trim:.2f}dB'] if trim else []),'-c:a','aac','-b:a','192k',
           '-shortest','-movflags','+faststart',dest)


def deliver(video,audio,dest,silent=False):
    """Join picture and score, and make sure the encoded sound still peaks under the delivery ceiling."""
    import music as scores
    mux(video,audio,dest)
    if silent:
        return None,0.0
    heard=scores.measure(dest)
    trim=0.0
    for _ in range(4):
        # The encoder can lift a transient by a decibel or two. Lower the whole track until it fits.
        if heard['true_peak_dbfs']<=scores.DELIVERY_PEAK:
            break
        trim=round(trim+heard['true_peak_dbfs']-scores.DELIVERY_PEAK+.4,2)
        mux(video,audio,dest,trim)
        heard=scores.measure(dest)
    require(heard['true_peak_dbfs']<=scores.DELIVERY_PEAK,'The sound still peaks above the ceiling after encoding.')
    return heard,trim


def verify(path,w,h,frames):
    video,audio=probe(path)
    require((video['width'],video['height'],video['codec_name'],int(video['nb_frames']))==(w,h,'h264',frames)
            and abs(float(video['duration'])-frames/24)<.01 and video.get('pix_fmt')=='yuv420p'
            and audio['codec_name']=='aac' and audio['channels']==2 and int(audio['sample_rate'])==48000,
            'Unexpected export duration or format.')


def measured(root,p,clips,*,portrait,portrait_width,music,ramp,smooth,even,names,changes):
    """The measured cut. Returns the report written to edit.json."""
    import edit
    from frame_review import inspect
    names=names or [c.stem for c in clips]
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        td=Path(tmp)
        files,takes=[],[]
        for i,clip in enumerate(clips):
            info=next(t for t in probe(clip) if t['codec_type']=='video')
            # Frame numbers must mean the same thing to the measurement and to the renderer.
            if info.get('r_frame_rate')!='24/1' or info.get('avg_frame_rate') not in ('24/1',None):
                clip=edit.conform(clip,td/f'take-{i}.mp4')
            files.append(clip)
            takes.append(dict(name=names[i],**edit.survey(clip,require)))
        step=2 if p.get('separate_transitions') else 1
        cut=edit.plan_cut(takes,continuous=bool(p.get('separate_transitions')),ramp=ramp,smooth=smooth,
                          even=range(0,len(takes),step) if even else ())
        pieces,offsets=cut['pieces'],edit.starts(cut['pieces'])
        frames=cut['frames']
        # Accent each material change: in a bridge when there is one, else late in the world's own take.
        accents,cuts=[],[]
        for n,shot in enumerate(p['shots']):
            world,carrier=n*step,n*step+step-1
            cuts.append(edit.locate(pieces,world,cut['spans'][world][0]) or 0)
            take=takes[carrier]
            first,last=cut['spans'][carrier]
            at=changes.get(names[carrier])
            source='review'
            if at is None:
                at,source=edit.change_point(take['colour'][first:last+1]),'measured'
                at=None if at is None else at+first
            if at is None:
                at,source=first+round(.6*(last-first)),'default'
            frame=edit.locate(pieces,carrier,int(min(max(at,first),last)))
            accents.append(dict(take=names[carrier],source_frame=int(at),frame=int(frame),how=source,
                                sound=shot['sound']))
        for t in takes:
            t.pop('grey'); t.pop('colour')
        parts=[]
        for k,piece in enumerate(pieces):
            part=td/f'piece-{k:03d}.mp4'
            made=edit.render_piece(piece,files,part,1920,1080)
            got=int(next(t for t in probe(part) if t['codec_type']=='video')['nb_frames'])
            require(got==made,'A piece of the cut came out at the wrong length. Check ffmpeg and retry.')
            parts.append('file '+part.name)
        (td/'parts.txt').write_text('\n'.join(parts)+'\n',encoding='ascii')
        silent=td/'wide-video.mp4'
        encode('-f','concat','-safe',1,'-i',td/'parts.txt','-map','0:v:0','-c:v','copy',silent)
        report=soundtrack(root,p,frames,[(a['frame'],a['sound']) for a in accents],cuts,music)
        report['delivered'],trim=deliver(silent,root/'score.wav',td/'wide.mp4',report['kind']=='off')
        verify(td/'wide.mp4',1920,1080,frames)
        # One pass over the finished wide cut: the true change at every frame, and where the marks are.
        colours=[c for c in (edit.colour_of(v) for v in (p.get('track') or {}).values()) if c]
        seen,track,ends=[],[],[]

        def watch(stream,fps):
            previous=None
            for _,image in stream:
                small=edit.grey(image)
                if previous is None:
                    ends.append(small)
                else:
                    seen.append(edit.change(previous,small))
                previous=small
                if colours:
                    track.append(edit.blobs(image,colours))
            ends.append(previous)
            return []

        review=inspect(td/'wide.mp4',frames/24,require,watch)
        # Check every seam in the finished picture, not in the plan.
        wrap=edit.change(ends[1],ends[0])
        for seam in cut['seams']:
            at=offsets[seam['piece']] if seam['piece']<len(pieces) else frames
            span=len(pieces[seam['piece']][7]) if seam.get('ramp') else edit.BRIDGE if seam['action']=='bridge' else 0
            zone=seen[max(0,at-1):at+span]
            if seam['loop']:
                zone=zone+[wrap]
            if seam.get('ramp'):
                zone=[]                         # a speed change raises the step by design
            seam['after']=round(max(zone),2) if zone else None
            seam['at_frame']=at%frames
            seam['ok']=seam['action']!='flag' and (not zone or max(zone)<=max(seam['limit'],
                       seam['change'] if seam['action'] in ('none','drop_repeat','cut') else 0)+1e-6)
        mode=portrait
        follow=None
        if mode=='follow':
            if not colours:
                mode,follow='fit',dict(used=False,reason='The brief gives no vivid colour for the mark or the prop.')
            else:
                windows,confidence=edit.follow(track,1920/1080)
                jumps=[abs(a[0]-b[0]) for a,b in zip(windows,windows[1:])]
                follow=dict(used=confidence>=edit.TRUST,confidence=round(confidence,3),
                            median_width=round(float(np.median([w for _,w in windows])),3),
                            widest=round(max(w for _,w in windows),3),fastest_move=round(max(jumps or [0]),4))
                if confidence<edit.TRUST:
                    mode='fit'
                    follow['reason']='The marks were not found in enough frames, so the whole frame is kept.'
        if mode=='follow':
            edit.render_tall(td/'wide.mp4',td/'tall-video.mp4',windows)
        else:
            width=portrait_width if portrait_width is not None else (None if mode=='crop' else 1.0)
            encode('-i',td/'wide.mp4','-map','0:v:0','-an','-vf',framing(1080,1920,width)+'setsar=1,format=yuv420p,'+edit.TAGS,
                   '-c:v','libx264','-preset','veryfast','-threads',2,'-crf',17,'-colorspace','bt709',
                   '-color_primaries','bt709','-color_trc','bt709','-color_range','tv',td/'tall-video.mp4')
        mux(td/'tall-video.mp4',root/'score.wav',td/'tall.mp4',trim)
        verify(td/'tall.mp4',1080,1920,frames)
        for name in ('wide.mp4','tall.mp4'):
            os.replace(td/name,root/name)
    loop=next((s for s in cut['seams'] if s['loop']),None)
    held=[f for f in review['flags'] if f['kind']=='freeze']
    attention=[s['seam']+': '+s.get('note','the change across this seam is still above the motion around it.')
               for s in cut['seams'] if not s['ok']]
    attention+=[f['note'] for f in held]
    result=dict(timing='measured',frames=frames,seconds=round(frames/24,4),typical_change=cut['typical'],
                takes=[dict(name=n,frames=len(t['diffs'])+1,used=s) for n,t,s in zip(names,takes,cut['spans'])],
                pieces=[dict(kind=q[0],take=names[q[1]],at_frame=o,
                             **(dict(first=q[2],last=q[3],frames=q[3]-q[2]+1) if q[0]=='clip' else
                                dict(after=q[2],to=names[q[3]],before=q[4],frames=q[5]) if q[0]=='bridge' else
                                dict(first=q[2],last=q[3],frames=len(q[7]),why='slow_start') if q[6]<q[5] else
                                dict(first=q[2],last=q[3],to=names[q[4]],to_first=q[5],to_last=q[6],frames=len(q[7]),
                                     why='lull')))
                        for q,o in zip(pieces,offsets)],
                notes=cut['notes'],seams=cut['seams'],loop=loop,accents=accents,
                portrait=dict(mode=mode,width=portrait_width,follow=follow),music=report,
                needs_attention=attention)
    (root/'edit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return result


def export(root,p,clips,*,portrait_width=None,timing='measured',portrait='follow',music=None,
           ramp=True,smooth=True,even=True,names=None,changes=None):
    require(timing in ('measured','beats'),'Choose measured or beats timing.')
    require(portrait in ('follow','fit','crop'),'Choose follow, fit or crop for the portrait cut.')
    segments = []
    for shot in p['shots']:
        segments.append(shot)
        if p.get('separate_transitions'):
            segments.append(dict(seconds=shot['bridge_seconds']))
    require(len(clips)==len(segments),'Use every world and transition.')
    from frame_review import export_review
    if timing=='measured':
        result=measured(root,p,clips,portrait=portrait,portrait_width=portrait_width,music=music,ramp=ramp,
                        smooth=smooth,even=even,names=names,changes=changes or {})
        for name in ('wide.mp4','tall.mp4'):
            export_review(root/name, result['frames']/24, require)
        return result
    choice=music or p.get('music','auto')
    if choice in ('auto','cues') and (choice=='cues' or p['region'] not in ('Japan','Korea','Southeast Asia')):
        score(root,p)
        report=dict(kind='cues')
    else:
        report=soundtrack(root,p,p['frames'],[(s['cue_frame'],s['sound']) for s in p['shots']],
                          [s['start_frame'] for s in p['shots']],music)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        td=Path(tmp)
        for name,w,h in [('wide',1920,1080),('tall',1080,1920)]:
            listing=[]
            for i,(s,clip) in enumerate(zip(segments,clips)):
                src=next(t for t in probe(clip) if t['codec_type']=='video')
                duration=float(src['duration'])
                require(duration+.001>=s['seconds'],'Clip too short.')
                part=td/f'{name}-{i}.mp4'
                length=24*s['seconds']
                # Retime the full source so that a guided end frame is never trimmed away.
                vf=(f"settb=AVTB,setpts=(PTS-STARTPTS)*{s['seconds']/duration:.10f},fps=24,"
                    + framing(w,h,portrait_width if portrait!='crop' else None) +
                    'setsar=1,format=yuv420p,tpad=stop_mode=clone:stop=1')
                encode('-i',clip,'-map','0:v:0','-an','-vf',vf,'-frames:v',length,
                       '-c:v','libx264','-preset','veryfast','-threads',2,'-crf',17,part)
                listing.append('file '+part.name)
            manifest=td/'parts.txt'
            manifest.write_text('\n'.join(listing)+'\n',encoding='ascii')
            output=td/(name+'.mp4')
            encode('-f','concat','-safe',1,'-i',manifest,'-i',root/'score.wav','-map','0:v:0',
                   '-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart',output)
            video,audio=probe(output)
            require((video['width'],video['height'],video['codec_name'],int(video['nb_frames']))==
                    (w,h,'h264',p['frames']) and abs(float(video['duration'])-p['frames']/24)<.01
                    and audio['codec_name']=='aac' and audio['channels']==2 and int(audio['sample_rate'])==48000,
                    'Unexpected export duration or format.')
        for name in ('wide.mp4','tall.mp4'):
            os.replace(td/name,root/name)
            export_review(root/name, p['frames']/24, require)
    result=dict(timing='beats',frames=p['frames'],seconds=p['frames']/24,music=report,needs_attention=[])
    (root/'edit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return result
