"""Offline direction and billing. No provider imports that load GPU weights."""
from decimal import Decimal, InvalidOperation
import json
import os
import re
from video_models import model_spec, InputError

from regions import LIBRARY, PARTS, profile, staging

IMAGES = {'flux': 'FLUX.1-schnell', 'gpt': None, 'banana': None, 'seedream': None, 'host': 'host'}
# 'host': the user's own agent renders with its built-in generator; the queue hands off inputs and imports the file.
TAIL = {'fal-kling', 'fal-seedance', 'ark', 'host'}
CHECKS = ('species', 'anchor', 'no_reference_residue', 'material', 'no_intrusions', 'transition', 'culture_fit')
MOTION_CHECKS = ('motion_cycle', 'physical_transition', 'loop_closure')
NEGATIVE = ('no extra subjects or limbs, no species change, no watermark, no labels, '
            'no logos, no pasted characters, no free-standing figurines, no sudden props, '
            'no frozen limbs, no gliding in a fixed pose, no jump cuts or dissolves')
STILL_NEGATIVE = ('One subject and one moving object only. No other animals or people, no extra limbs, no lettering, '
                  'signature, watermark or logo, no border, no split picture')
# The character design when the brief gives none. Without it image models drift to adult, realistic animals.
LOOK = ('Appealing storybook design with the proportions of a very young cub: a large round head about two fifths of its '
        'height, big glossy dark eyes set low and wide apart, a tiny soft face, a plump rounded body a little longer '
        'than the head is wide, and short sturdy limbs that can still run or reach. '
        'Never adult, slender or realistic in anatomy')


def require(ok, message):
    if not ok:
        raise InputError(message)


def text(s):
    require(isinstance(s, str) and 0 < len(s.strip()) <= 400 and s.isprintable(), 'Use short plain text.')
    return s.strip()


def rate(spec, local):
    try:
        n = Decimal(str(spec.get('unit_usd', 0)))
    except InvalidOperation:
        raise InputError('Invalid USD rate.') from None
    require(n.is_finite() and (n == 0 if local else 0 < n <= 10000) and n.as_tuple().exponent >= -8,
            'Enter a positive USD rate for each remote service. Local inference uses zero API cost.')
    return n


def video_settings(brief):
    if 'video' in brief:
        spec = brief['video']
    elif 'CRAFT_WORLDS_VIDEO' in os.environ:
        try:
            spec = json.loads(os.environ['CRAFT_WORLDS_VIDEO'])
        except ValueError:
            raise InputError('Set CRAFT_WORLDS_VIDEO to a video settings object.') from None
    else:
        spec = saved('video')
    require(isinstance(spec,dict) and isinstance(spec.get('provider'),str),
            'Choose a provider in the video settings.')
    return spec


def saved(kind):
    """The route chosen in setup. Without one, the user's own GPU counts only when it is really there."""
    from provider import video_cards
    from video_cards import setup
    try:
        route = setup.resolve(kind)
    except video_cards.CardError as exc:
        raise InputError(str(exc)) from None
    if route is None:
        require(setup.local_ready(kind)[0], setup.stop(kind))
        return {'provider': setup.LOCAL[kind][0]}
    if route['route'] != 'key':
        return {'provider': route['provider']}
    if kind == 'video':
        return dict(provider=route['provider'], card_rate=route['rate'], resolution=route['resolution'])
    return dict(provider=route['provider'], model=route['model'], unit_usd=route['rate'])


def colour(value):
    require(value is None or (isinstance(value,str) and re.fullmatch('#[0-9A-Fa-f]{6}',value)),
            'Give a colour as #RRGGBB.')
    return value


def world(entry, region):
    """One craft world: a library name, four strings, or an object. An object may change parts of a library world."""
    library = {w[0]: w for w in LIBRARY[region]}
    fields = ('name', 'material', 'exit', 'sound')
    if isinstance(entry, str):
        require(entry in library, 'Unknown regional craft.')
        entry = library[entry]
    if isinstance(entry, (tuple, list)):
        require(len(entry) == 4, 'Each world needs four fields.')
        entry = dict(zip(fields, entry))
    require(isinstance(entry, dict) and set(entry) <= set(fields+PARTS), 'Unknown field in a world.')
    given = dict(zip(fields, library.get(entry.get('name'), ())), **entry)
    require(all(k in given for k in fields), 'Each world needs a name, material, exit and sound.')
    given = {k: text(v) for k, v in given.items()}
    # A changed material needs its own staging, not the one written for the library material.
    known = library.get(given['name'], (None, None))[1] == given['material']
    return dict(staging(given['name'] if known else None, given['material']), **given)


def plan(b):
    region = text(b.get('region','Japan'))
    country = b.get('country')
    try:
        culture = profile(region, country)
    except ValueError as exc:
        raise InputError(str(exc)) from None
    subject, mark, prop = [text(b.get(k, culture[k])) for k in ('subject','anchor','driver')]
    look = text(b.get('look', LOOK)).rstrip('.')
    worlds = b.get('worlds', LIBRARY[region])
    if 'sequence' in b:
        picks = b['sequence']
        require('worlds' not in b and isinstance(picks,list), 'Choose a sequence or custom worlds.')
        index = {w[0]:w for w in LIBRARY[region]}
        require(all(isinstance(k,str) and k in index for k in picks), 'Unknown regional craft.')
        worlds = picks
    require(isinstance(worlds, list) and 2 <= len(worlds) <= 16, 'Choose 2 to 16 worlds.')
    worlds = [world(w, region) for w in worlds]
    require(len(set(w['name'] for w in worlds)) == len(worlds), 'Give each world a distinct name.')
    seconds = b.get('seconds', 4)
    seed = b.get('seed', 1)
    require(type(seconds) is int and 3 <= seconds <= 7, 'Use 3 to 7 seconds per world.')
    require(type(seed) is int and 0 <= seed < 2**30, 'Choose a nonnegative integer seed below 2^30.')
    img, vid = b['image'] if 'image' in b else saved('image'), video_settings(b)
    require(isinstance(img,dict) and isinstance(img.get('provider'),str), 'Choose a provider in the image settings.')
    ip, vp = img['provider'], vid['provider']
    retakes = b.get('retakes', 2)
    require(type(retakes) is int and 0 <= retakes <= 5, 'Use 0 to 5 automatic retakes per shot.')
    music = b.get('music', 'auto')
    require(isinstance(music,str) and 0 < len(music) <= 400 and music.isprintable(),
            'Set music to auto, cues, off or the path of your own audio file.')
    marks = dict(culture.get('track', {}))
    for key, field in (('anchor','anchor_color'),('driver','driver_color')):
        if field in b:
            marks[key] = colour(b[field])
        elif key in b:
            marks.pop(key, None)   # a custom mark or prop has no known colour until the brief gives one
    marks = {k:v for k,v in marks.items() if v}
    require(ip in IMAGES, 'Unknown image provider.')
    require(set(img) <= {'provider','model','unit_usd'} and 'look' not in img and
            set(vid) <= {'provider','model','unit_usd','first_last','resolution','card_rate','audio'}, 'Unknown settings. Keep credentials outside briefs.')
    require(type(vid.get('first_last',True)) is bool, 'Use true or false for first_last.')
    im = IMAGES[ip] or img.get('model','')
    require(isinstance(im,str) and re.fullmatch(r'[A-Za-z0-9._-]{2,100}', im), 'Give the exact image model ID.')
    unit = rate(img, ip in ('flux','host'))
    config = None
    currency = 'USD'
    if vp.startswith('card:'):
        from provider import video_cards
        card = video_cards.load(vp[5:])
        tail = vid.get('first_last', card['capabilities']['flf'])
        config = video_cards.quote(card, seconds, vid.get('card_rate'), vid.get('resolution'),
                                   tail, vid.get('audio',False))
        currency = config['currency']
        require(currency=='USD' or unit==0,'For non-USD cards use local keyframes to avoid mixing currencies.')
        vm, duration, run = config['model'], config['seconds'], Decimal(config['estimate'])
    else:
        require(not vid.get('first_last') or vp in TAIL, 'This preset does not support last-frame control.')
        vm, duration = ('host', None) if vp == 'host' else model_spec(vp, vid.get('model'))
        require(seconds <= (duration or seconds), 'Selected model returns a shorter clip. Change model or timing.')
        tail = vp in TAIL and vid.get('first_last', True) is True
        run = rate(vid, vp in ('wan','host')) * Decimal(str(duration or seconds))
    marking = (f'It carries {mark}. The mark stays at the same point of the body in every material and is plain, '
               'with no lettering, symbol or pattern inside.')
    identity = f'{subject[0].upper()+subject[1:]}. {look}. {marking}'
    master = (f'Character turnaround of one original character: {identity} Three views of the same character standing '
              'in a row, evenly spaced and equal in size: front view, right side view facing right, back view. The proportions, markings and '
              'colours match in all three. It is a finished, softly lit three-dimensional design with fine tactile '
              'surface detail, on a plain, empty, warm off-white background with a faint contact shadow. '
              'No scenery, no ornament, no other object, no lettering.')
    # Adapt the movement to the subject rather than the chosen material.
    legs = re.search(r'\b(lamb|sheep|goat|kid|tiger|cat|kitten|rabbit|hare|fox|dog|puppy|deer|fawn|horse|foal|calf|ox|pig|cub)\b',
                     subject,re.I)
    wings = not legs and re.search(r'\b(phoenix|bird|crane|rooster|sparrow|owl|dragonfly|butterfly)\b',subject,re.I)
    pose = ('It gallops to the right, caught in mid-stride with all four legs visible and its weight forward.' if legs else
            'It flies to the right, caught in mid-beat with both wings open and its body stretched forward.' if wings else
            'It moves to the right, caught in the middle of a clear, lively action.')
    default_cycle = ('Compress the hind legs, push off, extend the forelegs, land and flex again.'
                     if legs else
                     'Raise both wings, drive them down, tuck and lift again.'
                     if wings else
                     'Show a complete articulated action, from preparation through contact to recovery.')
    cycle = text(b.get('motion_cycle',default_cycle))
    # A guided bridge uses a full additional billable generation, retimed to two beats.
    span = seconds + int(tail)
    shots = []
    for i, here in enumerate(worlds):
        name, material, transition, sound = [here[k] for k in ('name','material','exit','sound')]
        there = worlds[(i+1)%len(worlds)]
        next_name, next_surface = there['name'], there['material']
        if i == len(worlds)-1:
            transition += " and " + culture['finish']
        closure = (' Match the opening pose, prop position and direction exactly.'
                   if i == len(worlds)-1 else '')
        move = ('track the subject from the side', 'track beside it and push in slowly',
                'track beside it and pull back slowly')[i%3]
        still = (f'A film still from inside a world made of one craft: {name}. '
                 f'The place: {here["place"]}. '
                 f'The character: {identity} In this world it is made of {material}: {here["body"]}. '
                 'No real fur, wool, feathers or skin are left anywhere: every tuft is shaped in that material. Its face, eyes and proportions still belong to the same character. '
                 f'The action: {pose} It is {here["footing"]}. {prop[0].upper()+prop[1:]} moves just ahead of it on the right, '
                 'about as large as its head, near the same surface, and keeps its own colours. '
                 'The camera is inside this place at the eye level of the character, which stands left of centre and '
                 'fills about half of the frame height, with nothing cut off and space above and below. '
                 'The place continues past every edge of the frame and has a near, a middle and a far distance; '
                 f'it is never a flat backdrop, a pattern sheet or an object on a table. {here["light"]}. '
                 + STILL_NEGATIVE + '.')
        # Every clip starts from a keyframe in which the subject already is this material.
        opening = (f'The first frame already shows the finished character made of {material}, in this place: {name}. ')
        motion = (f'{opening}{identity} Complete a visible motion cycle at least twice. {cycle} '
                  f'It is {here["footing"]}. Follow {prop}, which keeps moving ahead. Camera only: {move}. '
                  f'Until the final beat it stays {material}. In the final beat let it {transition}. '
                  f'Through that contact, and only there, it changes into {next_surface} and {next_name} appears around it, '
                  f'with the same subject and mark. Continue the action through the reveal.{closure}')
        handoff = here['exit']
        bridge = (f'The first frame shows the character made of {material} in {name}. {identity} '
                  f'Still following {prop}, let it {transition}. The camera follows through that opening in one move. '
                  f'At the point of contact {name} gives way to {next_name}, and the body of the character changes with it, '
                  f'visibly and continuously, into {next_surface}: {there["body"]}. By the last frame no trace of the '
                  f'first material is left. Keep travel direction, markings and scale. No cut, fade or new object.{closure}')
        if tail:
            motion = (f'{opening}{identity} It stays {material} from the first frame to the last: no change of material, '
                      f'no change of place. Complete the motion cycle at least twice. {cycle} '
                      f'It is {here["footing"]}. {prop[0].upper()+prop[1:]} keeps moving just ahead and draws it to the right. '
                      f'Camera only: {move}. End still in motion, close to the way out.')
        shots.append(dict(number=i+1,world=name,material=material,seconds=seconds,
                          start_frame=24*span*i,seed=seed+2*i+1,image_prompt=still,
                          motion=motion,motion_cycle=cycle,negative=NEGATIVE,camera=move,exit=transition,
                          sound=sound,cue_frame=24*span*(i+1)-12,next=(i+1)%len(worlds)+1,
                          staging={k:here[k] for k in PARTS},
                          bridge=bridge,handoff=handoff,bridge_seconds=int(tail),
                          generated_seconds=duration or seconds,image_price=str(unit),video_price=str(run)))
    return dict(region=region,country=country,sources=culture['sources'],ending=culture['finish'],
                subject=subject,anchor=mark,driver=prop,master=master,seed=seed,shots=shots,
                bpm=120,fps=24,frames=len(shots)*24*span,separate_transitions=tail,checks=CHECKS,clip_checks=MOTION_CHECKS,
                image=dict(provider=ip,model=im,master_reference=ip in ('banana','seedream','gpt')),video=dict(provider=vp,model=vm,first_last=tail,card=config),
                currency=currency,master_price=str(unit),full_price=str(unit+len(shots)*(unit+run*(1+int(tail)))),
                # Every job may be remade this many times. The worst case is every job using all of them.
                retake_limit=retakes,worst_case_price=str((1+retakes)*(unit+len(shots)*(unit+run*(1+int(tail))))),
                music=music,track=marks)
