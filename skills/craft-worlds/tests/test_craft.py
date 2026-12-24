import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

from PIL import Image
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import craft
import direct
import engines
import regions
import finish
import video_models as vm
import numpy as np
import checks
import edit
import music


class Cases(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('CRAFT_WORLDS_VIDEO',None)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'film'
        self.root.mkdir()
        # A private home: the routes a user saved in setup. Here both are the user's own GPU.
        self.home=Path(self.tmp.name)/'home'
        os.environ['HOME']=str(self.home)
        self.routes(image=dict(route='local',provider='flux',state='ready'),
                    video=dict(route='local',provider='wan',state='ready'))
        self.brief=json.loads((ROOT/'examples/japan.json').read_text())
        # Fixture clips carry no painted mark, so the colour checks get their own tests.
        self.brief.pop('anchor_color'); self.brief.pop('driver_color')
        self.setup_plan()

    def routes(self,**kinds):
        (self.home/'.creatorskills').mkdir(parents=True,exist_ok=True)
        (self.home/'.creatorskills/routes.json').write_text(json.dumps(kinds))

    def setup_plan(self):
        self.p=direct.plan(self.brief)
        self.q={'story':craft.digest(self.p),'takes':{}}

    def status(self):
        return craft.quote(self.p,self.q)

    def generate(self):
        craft.run(self.root,self.p,self.q,self.status()['approval'])

    def review(self,k,decision='accept'):
        evidence={}
        if k.startswith('clip') and decision=='accept':
            evidence=dict(cycle='Fixture: compression then extension.',handoff='Fixture: lift a paper edge.')
            if k=='clip3':
                evidence['loop']='Fixture: paper returns to opening wave.'
        craft.decide(self.root,self.p,self.q,k,decision,'Offline fixture review.',**evidence)

    def test_portrait_width(self):
        for x in (0,0.31,1.01,float('nan')):
            with self.assertRaises(direct.InputError):
                finish.framing(1080,1920,x)
        self.assertEqual(finish.framing(1920,1080,.64),finish.framing(1920,1080))
        self.assertNotIn('split',finish.framing(1080,1920))
        # A marker a quarter of the way across would be lost to a 9:16 crop.
        dest=self.root/'frame.png'
        finish.encode('-f','lavfi','-i','color=black:s=640x352:r=24:d=0.2,drawbox=144:140:32:72:white:fill',
                      '-vf',finish.framing(360,640,.64)+'format=rgb24','-frames:v',1,dest)
        with Image.open(dest) as frame:
            self.assertEqual(frame.size,(360,640))
            self.assertGreater(min(frame.getpixel((40,320))),230)
            self.assertLess(max(frame.getpixel((40,40))),25)

    def test_bundled_adapters(self):
        src=ROOT.parent/'world-city/scripts'
        if not src.exists():
            self.skipTest('Standalone distribution')
        for f in ('wan_local.py','video_models.py'):
            self.assertEqual((src/f).read_bytes(),(ROOT/'scripts'/f).read_bytes())

    def test_configured_model_and_loop(self):
        # The saved route is the user's own GPU here. Nothing is picked without one (see test_no_route_stops).
        self.assertEqual(self.p['video']['provider'],'wan')
        with patch.dict(os.environ,{'CRAFT_WORLDS_VIDEO':'{"provider":"fal-seedance","unit_usd":"0.10"}'}):
            plan=direct.plan(self.brief)
            self.assertEqual(plan['video']['provider'],'fal-seedance')
            jobs=craft.jobs(plan)
            self.assertEqual([jobs[f'bridge{i}']['last'] for i in (1,2,3)],['clip2','clip3','clip1'])
            explicit=direct.plan(dict(self.brief,video={'provider':'wan'}))
            self.assertFalse(explicit['video']['first_last'])
            self.assertEqual(explicit['video']['provider'],'wan')
        for value in ('', 'null', '[]', '{}','{"provider":"fal-seedance"}',
                      '{"provider":"wan","api_key":"forbidden"}'):
            with patch.dict(os.environ,{'CRAFT_WORLDS_VIDEO':value}),self.assertRaises(direct.InputError):
                direct.plan(self.brief)

    def test_articulated_motion(self):
        for region,phase in [('Korea','hind legs'),('Japan','hind legs'),('Southeast Asia','wings')]:
            plan=direct.plan(dict(region=region))
            for shot in plan['shots']:
                self.assertIn(phase,shot['motion_cycle'])
                self.assertIn(shot['motion_cycle'],shot['motion'])
                self.assertIn(shot['exit'],shot['motion'])
                self.assertIn('contact',shot['motion'])
            self.assertIn('opening pose',plan['shots'][-1]['motion'])
        custom=direct.plan(dict(self.brief,motion_cycle='Flex, push off, then land.'))
        self.assertIn('Flex, push off, then land.',custom['shots'][0]['motion'])
        manifest=json.loads((ROOT/'skill.json').read_text())
        self.assertEqual(manifest['qa']['checks'],list(direct.CHECKS+direct.MOTION_CHECKS))

    def test_video_review_needs_motion_and_contact(self):
        movie=self.root/'fixture.mp4'
        sheet=movie.with_suffix('.jpg')
        movie.write_bytes(b'fixture')
        sheet.write_bytes(b'sheet')
        for key in ['clip1','clip3']:
            record=dict(state='review',file=movie.name,sha256=craft.sha(movie),frame_count=1,review_mode='every_frame',sample_times=[0],
                        review_pages=[dict(first=0,last=0,file=sheet.name,sha256=craft.sha(sheet))])
            self.q['takes'][key]=[record]
            args=(self.root,self.p,self.q,key,'accept','Review fixture.')
            with self.assertRaises(direct.InputError):
                craft.decide(*args)
            with self.assertRaises(direct.InputError):
                craft.decide(*args,cycle='contact and extension')
            self.assertEqual(record['state'],'review')
            if key=='clip3':
                with self.assertRaises(direct.InputError):
                    craft.decide(*args,cycle='wingbeat',handoff='peel')
            self.review(key)
            self.assertEqual(craft.missing_observations(self.p,self.q,key),[])
            self.assertIn('motion_cycle',record['observations'])
            self.assertEqual('loop_closure' in record['checks'],key=='clip3')
            record.pop('observations')
            self.assertIn(key,self.status()['pending'])
            self.assertIsNone(self.status()['approval'])
            self.review(key,'motion_cycle,physical_transition')
            self.assertFalse(record['checks']['motion_cycle'])
            self.assertFalse(record['checks']['physical_transition'])
            self.assertEqual(record['state'],'rejected')

    def test_regional_loops(self):
        self.assertEqual(set(direct.LIBRARY), {'Japan','Korea','Southeast Asia'})
        for region in direct.LIBRARY:
            p=direct.plan({'region':region})
            self.assertGreaterEqual(len(p['shots']),7)
            self.assertGreaterEqual(len(p['sources']),3)
            self.assertIn(p['ending'],p['shots'][-1]['motion'])
            self.assertIn(p['anchor'],p['master'])
            self.assertEqual(p['shots'][-1]['next'],1)
            self.assertIn(p['shots'][0]['world'],p['shots'][-1]['motion'])
            for s in p['shots']:
                self.assertIn(p['anchor'],s['image_prompt'])
                self.assertIn(s['material'],s['motion'])
                self.assertEqual(s['cue_frame']%12,0)
        self.assertIn('back',p['master'])

    def test_region_validation(self):
        for b in [dict(region='unsupported'),dict(region='Korea',country='Vietnam'),
                  dict(region='Japan',sequence=['Ukiyo-e','Najeon'])]:
            with self.assertRaises(direct.InputError):
                direct.plan(b)
        self.assertEqual(len({direct.plan({'region':r})['anchor'] for r in direct.LIBRARY}),3)
        self.assertIn('Đông Hồ',direct.plan(dict(region='Southeast Asia',country='Vietnam'))['ending'])
        self.assertEqual(self.p['region'],'Japan')
        self.assertEqual(self.p['frames'],288)
        self.assertIn('lamb',self.p['subject'])
        self.assertIn('opening pose',self.p['ending'])
        self.assertEqual([s['world'] for s in self.p['shots']],self.brief['sequence'])

    def test_every_world_is_a_staged_place(self):
        for region,worlds in direct.LIBRARY.items():
            for name,material,_,_ in worlds:
                with self.subTest(name):
                    self.assertIn(name,regions.STAGING)           # none falls back to the generic place
                    for part in direct.PARTS:
                        self.assertTrue(20<len(regions.STAGING[name][part])<=400)
            for shot in direct.plan({'region':region})['shots']:
                for part in direct.PARTS:
                    self.assertIn(shot['staging'][part],shot['image_prompt'])
        self.assertEqual(set(regions.STAGING),{w[0] for v in direct.LIBRARY.values() for w in v})
        # The same character design reaches the turnaround, every still and every clip.
        for prompt in [self.p['master']]+[s[k] for s in self.p['shots'] for k in ('image_prompt','motion','bridge')]:
            self.assertIn(self.p['subject'][1:],prompt)
            self.assertIn(direct.LOOK,prompt)
            self.assertIn('no lettering, symbol or pattern inside',prompt)
        own=direct.plan(dict(self.brief,look='A tall paper crane-like silhouette'))
        self.assertNotIn(direct.LOOK,own['master'])

    def test_custom_worlds(self):
        brief={k:v for k,v in self.brief.items() if k!='sequence'}
        craft_object=dict(name='Bamboo weave',material='split bamboo woven in open hexagons',exit='slip through a gap',sound='wood tap')
        plan=direct.plan(dict(brief,worlds=['Ukiyo-e',dict(name='Washi lantern',place='a long paper tunnel'),craft_object,
                                            ['Felt','pressed wool felt','push through a slit','cloth rustle']]))
        first,second,third,fourth=[s['staging'] for s in plan['shots']]
        self.assertEqual(first,regions.STAGING['Ukiyo-e'])
        self.assertEqual(second,dict(regions.STAGING['Washi lantern'],place='a long paper tunnel'))
        self.assertIn('split bamboo woven in open hexagons',third['place'])
        self.assertIn('pressed wool felt',fourth['body'])
        # A library name with another material does not borrow staging written for the library material.
        other=direct.plan(dict(brief,worlds=['Ukiyo-e',['Maki-e','red lacquer','lift a lid','lacquer tap']]))
        self.assertIn('red lacquer',other['shots'][1]['staging']['place'])
        for bad in (['Ukiyo-e','Najeon'],['Ukiyo-e',dict(name='X')],['Ukiyo-e',dict(craft_object,colour='red')],['Ukiyo-e',['a','b']]):
            with self.assertRaises(direct.InputError):
                direct.plan(dict(brief,worlds=bad))

    def test_motion_agrees_with_the_first_frame(self):
        guided=direct.plan(dict(self.brief,image=dict(provider='host'),video=dict(provider='host')))
        single=self.p
        for plan in (guided,single):
            for shot in plan['shots']:
                self.assertTrue(shot['motion'].startswith('The first frame already shows the finished character made of '+shot['material']))
                self.assertNotIn('take on',shot['motion'])
        for i,shot in enumerate(guided['shots']):
            after=guided['shots'][(i+1)%3]
            self.assertIn('no change of material',shot['motion'])      # the change belongs to the bridge
            self.assertNotIn(after['material'],shot['motion'])
            self.assertIn(after['material'],shot['bridge'])
            self.assertIn(after['staging']['body'],shot['bridge'])
            self.assertIn(shot['exit'],shot['bridge'])
        for i,shot in enumerate(single['shots']):                       # no bridges: the last beat carries the change
            self.assertIn(single['shots'][(i+1)%3]['material'],shot['motion'])

    def test_missing_parts_are_named(self):
        import needs
        with patch.object(needs,'find_spec',side_effect=lambda m:None if m=='cv2' else True),\
             patch.object(needs.shutil,'which',return_value='/x'):
            said=needs.report()
        for words in ('OpenCV','pip install opencv-python-headless','Nothing was sent'):
            self.assertIn(words,said)
        self.assertNotIn('Pillow',said)
        with patch.object(needs,'find_spec',return_value=True),patch.object(needs.shutil,'which',return_value=None):
            self.assertIn('Missing programs: ffmpeg, ffprobe',needs.report())
        with patch.object(needs,'find_spec',return_value=True),patch.object(needs.shutil,'which',return_value='/x'):
            self.assertIsNone(needs.report())
        self.assertIn('opencv-python-headless',needs.explain(ModuleNotFoundError('x',name='cv2')))
        # The real command, on a Python without OpenCV, says so before it plans anything.
        hide=self.root/'hide.py'
        hide.write_text('import runpy,sys\nimport importlib.util as u\nreal=u.find_spec\n'
                        "u.find_spec=lambda n,*a:None if n=='cv2' else real(n,*a)\n"
                        'sys.path.insert(0,sys.argv[1]);sys.argv=sys.argv[2:]\n'
                        "runpy.run_path(sys.argv[0],run_name='__main__')\n")
        run=sp.run([sys.executable,'-B',hide,ROOT/'scripts',ROOT/'scripts/craft.py',self.root/'new','plan',ROOT/'examples/japan.json'],
                   capture_output=True,text=True)
        self.assertNotEqual(run.returncode,0)
        self.assertIn('Missing Python packages: OpenCV',run.stderr)
        self.assertFalse((self.root/'new').exists())
        self.assertIn('opencv-python-headless',(ROOT/'SKILL.md').read_text())

    def test_billing_full_preset(self):
        self.brief.update(image=dict(provider='gpt',model='gpt-image-1',unit_usd='0.05'),
                          video=dict(provider='fal-kling',unit_usd='0.12'))
        self.setup_plan()
        self.assertEqual(self.status()['initial_project'],'3.80')
        self.assertEqual(self.status()['estimate'],'0.05')
        self.assertEqual(craft.jobs(self.p)['bridge3']['last'],'clip1')
        self.assertEqual(self.p['shots'][0]['generated_seconds'],5)
        self.assertEqual(self.p['shots'][0]['seconds'],4)

    def test_bad_rate_short_preset_and_reserved_models(self):
        for spec in [dict(provider='fal-wan',unit_usd=1),dict(provider='ark',model='ep-test'),
                     dict(provider='kling',unit_usd='NaN'),dict(provider='runway',unit_usd=-1),
                     dict(provider='runway',unit_usd=0)]:
            with self.assertRaises(direct.InputError):
                direct.plan(dict(self.brief,video=spec))

    def test_frame_endings(self):
        f=self.root/'end.png'
        Image.new('RGB',(32,32),'teal').save(f)
        with patch.object(vm.Transport,'request') as send:
            client=engines.Ends(f)
            client.request(vm.ARK,{},dict(content=[]))
            self.assertEqual(send.call_args.args[2]['content'][-1]['role'],'last_frame')
            client.request(vm.FAL_HOST+'/'+vm.MODELS['fal-kling'][0],{},{})
            self.assertTrue(send.call_args.args[2]['end_image_url'].startswith('data:image/jpeg'))
            with self.assertRaises(direct.InputError):
                client.request('https://example.invalid',{},{})

    def test_remote_image_wires(self):
        buf=io.BytesIO()
        Image.new('RGB',(22,22),'gold').save(buf,'PNG')
        raw=base64.b64encode(buf.getvalue()).decode()
        for p,key in [('gpt','OPENAI_API_KEY'),('banana','GEMINI_API_KEY'),('seedream','ARK_API_KEY')]:
            client=Mock()
            client.request.return_value=dict(data=[dict(b64_json=raw)],
                candidates=[dict(content=dict(parts=[dict(inlineData=dict(data=raw))]))])
            with patch.dict(os.environ,{key:'dummy-marker'},clear=True):
                target=self.root/(p+'.png')
                engines.still(dict(provider=p,model='gemini-test'),'bird',5,target,client)
                self.assertNotIn(b'dummy-marker',target.read_bytes())
                url,headers,body=client.request.call_args.args
                self.assertNotIn('dummy-marker',url+json.dumps(body))
                self.assertIn('dummy-marker',str(headers))
                self.assertEqual(client.request.call_count,1)

    def test_unsupported_tail_rejected(self):
        with self.assertRaises(direct.InputError):
            direct.plan(dict(self.brief,video=dict(provider='wan',first_last=True)))

    def test_master_reference_and_early_keys(self):
        self.brief.update(image=dict(provider='banana',model='gemini-test',unit_usd=.1),
                          video=dict(provider='fal-seedance',unit_usd=.2))
        self.setup_plan()
        with patch.object(craft,'still') as generate:
            generate.side_effect=lambda spec,prompt,seed,dest,master: dest.write_bytes(b'still')
            self.generate()
            self.review('master')
            self.assertEqual(list(self.status()['proposed']),['key1','key2'])
            self.generate()
            self.assertEqual(generate.call_args.kwargs['master'],self.root/'master-1.png')
            self.assertEqual(craft.jobs(self.p)['bridge1']['last'],'clip2')

    def test_no_key_no_request(self):
        client=Mock()
        with patch.dict(os.environ,{},clear=True),self.assertRaises(direct.InputError):
            engines.still(dict(provider='gpt',model='gpt-image-1'),'test',1,self.root/'x.png',client)
        client.request.assert_not_called()

    def test_gpt_edits_with_master(self):
        master=self.root/'m.png'; Image.new('RGB',(8,8)).save(master)
        buf=io.BytesIO(); Image.new('RGB',(16,9),'red').save(buf,format='PNG')
        client=Mock(); client.form.return_value={'data':[{'b64_json':base64.b64encode(buf.getvalue()).decode()}]}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'k'},clear=True):
            engines.still(dict(provider='gpt',model='gpt-image-1'),'p',1,self.root/'y.png',client,master)
        url,_,fields,files=client.form.call_args[0]
        self.assertTrue(url.endswith('/images/edits'))
        self.assertEqual(fields['quality'],'high')
        self.assertEqual(files[0][0],'image[]')
        client.request.assert_not_called()
        with patch.dict(os.environ,{},clear=True),self.assertRaises(direct.InputError):
            engines.still(dict(provider='gpt',model='gpt-image-1'),'p',1,self.root/'z.png',Mock(),master)
        self.assertTrue(direct.plan(dict(self.brief,image=dict(provider='gpt',model='gpt-image-1',unit_usd='0.2')))['image']['master_reference'])

    def test_uncertain_jobs_cannot_repeat(self):
        old=self.status()['approval']
        with patch.object(craft,'still',side_effect=TimeoutError) as post:
            with self.assertRaises(TimeoutError):
                self.generate()
            self.q=json.loads((self.root/'qa.json').read_text())
            with self.assertRaises(direct.InputError):
                craft.run(self.root,self.p,self.q,old)
            self.assertEqual(post.call_count,1)
            self.review('master','resolve')
            craft.revise(self.p,self.q,'master','Use frontal diffuse light.')
            self.assertNotEqual(old,self.status()['approval'])
            self.assertNotEqual(self.p['seed'],self.status()['proposed']['master']['seed'])

    def test_host_generator_handoff_and_attach(self):
        self.brief['image']=dict(provider='host')
        self.brief['video']=dict(provider='host')
        self.setup_plan()
        self.assertTrue(self.p['separate_transitions'])
        self.assertEqual(self.status()['estimate'],'0')
        out=self.root/'made'; out.mkdir()
        with patch.object(craft,'still') as s,patch.object(craft,'animate') as v:
            self.generate()
            s.assert_not_called(); v.assert_not_called()
        brief=json.loads((self.root/'handoff/master/brief.json').read_text())
        self.assertEqual(brief['id'],'master')
        self.assertEqual(self.status()['scope'],'blocked')
        self.assertEqual(self.status()['pending'],['master'])
        Image.new('RGB',(160,90),'navy').save(out/'m.png')
        with self.assertRaises(direct.InputError):
            craft.attach(self.root,self.p,self.q,'master',out/'m.mp4')
        craft.attach(self.root,self.p,self.q,'master',out/'m.png')
        self.review('master')
        with patch.object(craft,'still'),patch.object(craft,'animate'):
            self.generate()
        self.assertTrue((self.root/'handoff/key1/master.png').is_file())
        for k in self.status()['pending']:
            Image.new('RGB',(160,90),'teal').save(out/(k+'.png'))
            craft.attach(self.root,self.p,self.q,k,out/(k+'.png'))
            self.review(k)
        with patch.object(craft,'still'),patch.object(craft,'animate'):
            self.generate()
        self.assertTrue((self.root/'handoff/clip1/first.png').is_file())
        finish.encode('-f','lavfi','-i','color=gray:s=160x90:r=12:d=4','-c:v','libx264','-preset','ultrafast',out/'still.mp4')
        craft.attach(self.root,self.p,self.q,'clip1',out/'still.mp4')
        take=self.q['takes']['clip1'][-1]
        # A still clip fails the motion check by measurement and is queued for a corrected retake.
        self.assertEqual(take['state'],'revised')
        self.assertLess(take['motion'],1)
        self.assertEqual(take['flags'][-1]['kind'],'low_motion')
        self.assertEqual([f['check'] for f in take['auto']],['motion'])
        self.assertIn('moving',take['revision']['prompt'])
        self.assertEqual(list(self.status()['proposed']),['clip1'])

    def test_motion_flags_find_held_tail_and_jump(self):
        import frame_review
        diffs=[20.0]*100+[60.0]+[0.1]*20
        kinds=[f['kind'] for f in frame_review.motion_flags(diffs)]
        self.assertEqual(kinds,['freeze','jump'])
        self.assertEqual(frame_review.motion_flags([20.0]*50),[])

    def test_guided_bridges_use_decoded_endpoints_and_separate_approval(self):
        self.brief['video']=dict(provider='fal-kling',unit_usd=.12)
        self.setup_plan()
        def frame(spec,prompt,seed,dest,master=None):
            Image.new('RGB',(160,90),'navy').save(dest)
        def film(spec,args,dest):
            if dest.name.startswith('bridge'):
                self.assertTrue(args['last'].is_file())
                self.assertNotEqual(craft.sha(args['first']),craft.sha(args['last']))
            else:
                self.assertIsNone(args['last'])
            finish.encode('-f','lavfi','-i','testsrc2=size=160x90:rate=12:duration=4',
                          '-c:v','libx264','-preset','ultrafast',dest)
        with patch.object(craft,'still',side_effect=frame),patch.object(craft,'animate',side_effect=film):
            for stage in ('master','trial-keys','trial','batch-keys','batch','bridges'):
                state=self.status()
                self.assertEqual(state['scope'],stage)
                self.generate()
                for name in state['proposed']:
                    craft.decide(self.root,self.p,self.q,name,'accept','Fixture pages checked.',
                                 cycle='Push off',handoff='Enter curl',loop='Join first pose')
            self.assertEqual(self.status()['scope'],'done')
            self.assertEqual(self.p['frames'],360)
            clips=craft.timeline(self.root,self.p,self.q)
            self.assertEqual(len(clips),6)
            if os.getenv('CRAFT_EXPORT_TEST')=='1':
                finish.export(self.root,self.p,clips,timing='beats')   # the fixed grid
                for name in ('wide','tall'):
                    data=json.loads((self.root/(name+'.frames.json')).read_text())
                    self.assertEqual(data['frame_count'],360)
                    self.assertEqual(data['review_pages'][-1]['last'],359)
            self.q['takes']['bridge3'][-1]['inputs']['last']='changed'
            with self.assertRaises(direct.InputError):
                craft.timeline(self.root,self.p,self.q)

    # ---------- guided setup ----------

    def test_no_route_stops(self):
        from provider import video_cards
        from video_cards import setup
        (self.home/'.creatorskills/routes.json').unlink()
        with patch.object(setup,'gpu',return_value=False),self.assertRaises(direct.InputError) as stop:
            direct.plan(self.brief)
        for words in ('No image route is set up','setup status','own generator','API key','own GPU',
                      'Do not pick a paid service'):
            self.assertIn(words,str(stop.exception))
        # A key in the environment is not a choice.
        with patch.dict(os.environ,{'FAL_KEY':'x'*40,'OPENAI_API_KEY':'y'*40}),patch.object(setup,'gpu',return_value=False):
            with self.assertRaises(direct.InputError):
                direct.plan(self.brief)
        # The user's own GPU counts only when the weights and CUDA are really there.
        weights=self.root/'weights'; weights.mkdir(); (weights/'model_index.json').write_text('{}')
        with patch.dict(os.environ,{'WAN_MODEL_DIR':str(weights),'FLUX_MODEL_DIR':str(weights)}):
            with patch.object(setup,'gpu',return_value=False),self.assertRaises(direct.InputError):
                direct.plan(self.brief)
            with patch.object(setup,'gpu',return_value=True):
                plan=direct.plan(self.brief)
        self.assertEqual((plan['image']['provider'],plan['video']['provider']),('flux','wan'))

    def test_saved_routes_drive_the_plan(self):
        self.routes(image=dict(route='host',provider='host',state='ready'),
                    video=dict(route='key',provider='card:minimax-h3-global',rate='0.25',resolution='768P',state='ready'))
        plan=direct.plan(self.brief)
        self.assertEqual((plan['image']['provider'],plan['video']['provider']),('host','card:minimax-h3-global'))
        self.assertEqual(plan['video']['card']['rate'],'0.25')
        self.routes(image=dict(route='host',provider='host',state='ready'),
                    video=dict(route='key',provider='card:minimax-h3-global',rate='0.25',resolution='768P',state='key_ok'))
        with self.assertRaises(direct.InputError) as stop:
            direct.plan(self.brief)
        self.assertIn('setup is not finished',str(stop.exception))
        # A brief that names its engines is an explicit choice and needs no saved route.
        explicit=direct.plan(dict(self.brief,image=dict(provider='host'),video=dict(provider='host')))
        self.assertEqual(explicit['video']['provider'],'host')

    # ---------- bounded rework ----------

    def clip(self,dest,xs,*,size=(160,90),mark=True,hold=0,fps=24,crf=4,tracked=False):
        """A scene that scrolls with x, with a vermilion dot and a larger red ball riding on it.

        tracked: the camera follows the subject, so the marks stay put while the scene slides past.
        """
        import cv2 as cv
        w,h=size
        rng=np.random.default_rng(3)
        coarse=rng.integers(50,200,(max(2,h*12//160),72,1)).astype(np.uint8)     # grey, so only the marks have a hue
        base=cv.cvtColor(cv.resize(coarse,(4*w,h),interpolation=cv.INTER_CUBIC),cv.COLOR_GRAY2BGR)
        frames=[]
        for x in xs:
            shift=int(round(x*w/160))%(3*w)
            frame=base[:,shift:shift+w].copy()
            if mark:
                at=w//4 if tracked else int(round(x*w/160))%w if w!=160 else int(round(x))
                cv.circle(frame,(at,h//2),max(3,h//14),(52,66,227),-1)
                cv.circle(frame,(at+w//3,h//2+h//8),max(5,h//8),(46,16,200),-1)
            frames.append(frame)
        frames+=[frames[-1]]*hold
        proc=sp.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}',
                       '-r',str(fps),'-i','-','-c:v','libx264','-preset','ultrafast','-crf',str(crf),'-pix_fmt','yuv420p',
                       str(dest)],stdin=sp.PIPE)
        for frame in frames:
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        self.assertEqual(proc.wait(),0)
        return dest

    def to_clip1(self):
        def frame(spec,prompt,seed,dest,master=None):
            Image.new('RGB',(160,90),'navy').save(dest)
        with patch.object(craft,'still',side_effect=frame):
            for name in ('master','key1'):
                self.generate()
                self.review(name)
        self.assertEqual(list(self.status()['proposed']),['clip1'])

    def test_failed_takes_are_remade_within_the_limit(self):
        self.brief.update(video=dict(provider='fal-wan',unit_usd='0.10'),seconds=3)
        self.setup_plan()
        self.to_clip1()
        offer=self.status()
        # 3.875 s at 0.10: one attempt, and the most this stage can cost with two retakes.
        self.assertEqual((offer['estimate'],offer['worst_case'],offer['retake_limit']),('0.38750','1.16250',2))
        self.assertEqual(self.p['worst_case_price'],str(3*craft.Decimal(self.p['full_price'])))
        made=[]
        def film(spec,args,dest):
            made.append(args['prompt'])
            if len(made)==1:                      # a still picture: nothing moves
                finish.encode('-f','lavfi','-i','color=gray:s=160x90:r=24:d=3','-c:v','libx264','-preset','ultrafast',dest)
            else:
                self.clip(dest,[20+1.5*k for k in range(72)],mark=False)
        with patch.object(craft,'animate',side_effect=film):
            self.generate()
        takes=self.q['takes']['clip1']
        self.assertEqual([t['state'] for t in takes],['revised','review'])
        self.assertEqual([f['check'] for f in takes[0]['auto']],['motion'])
        self.assertFalse(takes[0]['checks']['motion_cycle'])
        self.assertNotEqual(takes[0]['seed'],takes[1]['seed'])
        self.assertIn('No held or static frames',made[1])
        self.assertNotIn('No held or static frames',made[0])
        self.assertEqual(self.status()['retakes_used'],{'clip1':1})

    def test_rework_stops_with_reason_and_options(self):
        self.to_clip1()
        calls=[]
        def film(spec,args,dest):
            calls.append(1)
            finish.encode('-f','lavfi','-i','color=gray:s=160x90:r=24:d=4','-c:v','libx264','-preset','ultrafast',dest)
        with patch.object(craft,'animate',side_effect=film):
            with self.assertRaises(direct.InputError) as stop:
                self.generate()
            self.assertEqual(len(calls),3)              # the first take and two retakes, then no more
            self.assertIn('failed 3 times',str(stop.exception))
            state=self.status()
            self.assertEqual((state['scope'],state['approval']),('stopped',None))
            report=state['stopped'][0]
            self.assertEqual((report['id'],report['attempts']),('clip1',3))
            self.assertIn('under 3.0',report['failed'][0])
            self.assertTrue(any('allow clip1 1' in o for o in report['options']))
            with self.assertRaises(direct.InputError):
                craft.revise(self.p,self.q,'clip1','Run faster.')
            craft.allow(self.p,self.q,'clip1',1)
            self.assertEqual(list(self.status()['proposed']),['clip1'])
            with self.assertRaises(direct.InputError):
                self.generate()
            self.assertEqual(len(calls),4)
            # The reviewer watched it and overrides the measurement: the take goes to review by eye.
            with self.assertRaises(direct.InputError):
                craft.reopen(self.q,'key1','Not an automatic rejection.')
            craft.reopen(self.q,'clip1','A locked-off shot by design.')
            take=self.q['takes']['clip1'][-1]
            self.assertEqual((take['state'],take['override']['auto'][0]['check']),('review','motion'))
            self.assertEqual(self.status()['scope'],'blocked')
            self.review('clip1')
            self.assertEqual(self.q['takes']['clip1'][-1]['state'],'accepted')

    def test_review_rejections_share_the_limit(self):
        self.to_clip1()
        def film(spec,args,dest):
            self.clip(dest,[20+1.5*k for k in range(96)],mark=False)
        with patch.object(craft,'animate',side_effect=film):
            for n in range(3):
                self.generate()
                self.review('clip1','material')
                if n<2:
                    craft.revise(self.p,self.q,'clip1',f'Make the body more like carved wood, pass {n}.')
            with self.assertRaises(direct.InputError):
                craft.revise(self.p,self.q,'clip1','Once more.')
            self.assertEqual(self.status()['scope'],'stopped')

    def test_automatic_checks(self):
        ok=dict(frame_count=96,fps=24.0,motion=12.0,flags=[])
        self.assertEqual(checks.judge(ok,4),[])
        self.assertEqual([f['check'] for f in checks.judge(dict(ok,motion=1.2),4)],['motion'])
        self.assertEqual([f['check'] for f in checks.judge(ok,5)],['length'])
        tail=dict(kind='freeze',first=80,last=95)
        self.assertEqual([f['check'] for f in checks.judge(dict(ok,flags=[tail]),4)],['length'])   # 80 moving frames
        self.assertEqual(checks.judge(dict(ok,flags=[tail]),3),[])                                  # trimmed in the edit
        self.assertEqual([f['check'] for f in checks.judge(dict(ok,flags=[dict(kind='freeze',first=30,last=44)]),3)],
                         ['held_frames'])
        self.assertEqual([f['check'] for f in checks.judge(dict(ok,flags=[dict(kind='jump',frame=60,value=44.2)]),3)],
                         ['jump'])
        self.assertEqual([f['check'] for f in checks.judge(ok,4,share=.1)],['mark'])
        self.assertIn('a round seal',checks.direction([dict(check='mark')],'a round seal'))

    def test_mark_is_checked_by_colour(self):
        self.brief.update(anchor_color='#E34234',driver_color='#C8102E')
        self.setup_plan()
        self.assertEqual(self.p['track'],dict(anchor='#E34234',driver='#C8102E'))
        self.to_clip1()
        made=[]
        def film(spec,args,dest):
            made.append(1)
            self.clip(dest,[20+1.5*k for k in range(96)],mark=len(made)>1)
        with patch.object(craft,'animate',side_effect=film):
            self.generate()
        takes=self.q['takes']['clip1']
        self.assertEqual([f['check'] for f in takes[0]['auto']],['mark'])
        self.assertFalse(takes[0]['checks']['anchor'])
        self.assertIn('clearly visible',takes[0]['revision']['prompt'])
        self.assertEqual(takes[1]['state'],'review')
        # A custom mark without a stated colour is never judged by colour.
        plain=direct.plan(dict(region='Japan',anchor='a blue star on the flank'))
        self.assertNotIn('anchor',plain['track'])

    # ---------- regional scores ----------

    def test_regional_scores(self):
        expected={'Japan':{'koto','shakuhachi','taiko','bell'},'Korea':{'gayageum','daegeum','janggu','gong'},
                  'Southeast Asia':{'metallophone','gong','flute','drum'}}
        self.assertEqual(set(music.REGIONS),set(direct.LIBRARY))
        seconds,accents=9.0,[3.0,6.5]
        for region,parts in expected.items():
            with self.subTest(region):
                mix,report=music.compose(region,seconds,accents,7,cues=[(3.0,'paper rustle')])
                self.assertEqual(mix.shape,(int(seconds*48000),2))
                self.assertTrue(parts<=set(report['parts']))
                self.assertTrue(all(report['parts'][k]>0 for k in parts))
                self.assertAlmostEqual(report['lufs'],-15,delta=.6)
                self.assertLess(report['true_peak_dbfs'],-1)
                mono=mix.mean(1)
                def level(t,span=.3):
                    part=mono[int(t*48000):int((t+span)*48000)]
                    return float(np.sqrt((part**2).mean()))
                usual=float(np.median([level(t) for t in np.arange(0,seconds-.3,.3)]))
                for t in accents:                      # each material change is marked
                    self.assertGreater(level(t),1.15*usual)
                # The end runs into the start: no fade to silence and no step at the join.
                self.assertGreater(level(seconds-.3),.15*usual)
                self.assertLess(abs(float(mono[0]-mono[-1])),.08)
                wav=self.root/(region.replace(' ','')+'.wav')
                music.write_wav(wav,mix)
                heard=music.measure(wav)               # ffmpeg's own meter
                self.assertAlmostEqual(heard['lufs'],-15,delta=1.0)
                self.assertLess(heard['true_peak_dbfs'],-1)
        again,_=music.compose('Japan',4.0,[2.0],7)
        same,_=music.compose('Japan',4.0,[2.0],7)
        other,_=music.compose('Japan',4.0,[2.0],8)
        self.assertTrue(np.array_equal(again,same))
        self.assertFalse(np.array_equal(again,other))

    def test_music_choices_and_own_file(self):
        frames=72
        accents=[(40,'paper rustle')]
        report=finish.soundtrack(self.root,self.p,frames,accents,[0,48],'off')
        self.assertEqual(report['kind'],'off')
        with __import__('wave').open(str(self.root/'score.wav')) as audio:
            self.assertEqual(audio.getnframes(),frames*2000)
            self.assertFalse(any(audio.readframes(frames*2000)))
        report=finish.soundtrack(self.root,self.p,frames,accents,[0,48],'cues')
        self.assertEqual(report['kind'],'cues')
        self.assertAlmostEqual(report['measured']['lufs'],-15,delta=1.5)
        beats=json.loads((self.root/'beats.json').read_text())
        self.assertEqual([b['frame'] for b in beats if b['cut']],[0,48])
        self.assertEqual([b['frame'] for b in beats if b.get('accent')],[40])
        # The user's own file: quiet and long enough, so it is trimmed and raised to the target.
        own=self.root/'own.wav'
        t=np.arange(5*48000)/48000
        music.write_wav(own,np.repeat((.02*np.sin(2*np.pi*440*t))[:,None],2,1))
        report=finish.soundtrack(self.root,self.p,frames,accents,[0,48],str(own))
        self.assertEqual(report['kind'],'file')
        self.assertLess(report['source_lufs'],-30)
        self.assertAlmostEqual(report['lufs'],-15,delta=1.5)
        self.assertLess(report['true_peak_dbfs'],-1)
        with __import__('wave').open(str(self.root/'score.wav')) as audio:
            self.assertEqual(audio.getnframes(),frames*2000)
        short=self.root/'short.wav'
        music.write_wav(short,np.zeros((48000,2))+.1)
        with self.assertRaises(direct.InputError) as stop:
            finish.soundtrack(self.root,self.p,frames,accents,[0,48],str(short))
        self.assertIn('1.00 s',str(stop.exception)); self.assertIn('3.00 s',str(stop.exception))
        with self.assertRaises(direct.InputError):
            finish.soundtrack(self.root,self.p,frames,accents,[0,48],str(self.root/'missing.wav'))
        self.assertEqual(direct.plan(dict(self.brief,music='off'))['music'],'off')
        with self.assertRaises(direct.InputError):
            direct.plan(dict(self.brief,music=''))

    # ---------- measured edit ----------

    def survey(self,name,xs,**kw):
        return dict(name=name,**edit.survey(self.clip(self.root/(name+'.mp4'),xs,**kw),direct.require))

    def test_held_frames_and_duplicates_are_trimmed(self):
        self.assertEqual(edit.usable([12.0]*40+[.1]*9),(0,40))
        self.assertEqual(edit.usable([.1]*4+[12.0]*40),(4,44))
        self.assertEqual(edit.usable([12.0]*40+[.1]*2),(0,42))            # two frames are not a held tail
        a=self.survey('a',[20+2*k for k in range(30)],hold=8,crf=0)
        b=self.survey('b',[78+2*k for k in range(30)],crf=0)              # opens on the last picture of a
        cut=edit.plan_cut([a,b],loop=False)
        self.assertEqual(cut['spans'][0],[0,29])
        self.assertEqual(cut['notes'][0]['kind'],'held_frames')
        self.assertEqual(cut['seams'][0]['action'],'drop_repeat')
        self.assertEqual(cut['spans'][1][0],1)
        self.assertEqual(cut['frames'],30+29)

    def test_seam_jump_is_measured_trimmed_or_bridged(self):
        a=self.survey('a',[20+2*k for k in range(40)])
        smooth=self.survey('s',[100+2*k for k in range(20)])
        cut=edit.plan_cut([a,smooth],loop=False)
        self.assertEqual(cut['seams'][0]['action'],'none')
        self.assertLessEqual(cut['seams'][0]['change'],cut['seams'][0]['limit'])
        # The incoming take starts 8 frames back: a closer pair exists, so frames are dropped, none invented.
        back=self.survey('k',[84+2*k for k in range(30)])
        cut=edit.plan_cut([a,back],loop=False)
        seam=cut['seams'][0]
        self.assertGreater(seam['raw'],seam['limit'])
        self.assertEqual(seam['action'],'trim')
        self.assertEqual(seam['dropped_tail']+seam['dropped_head'],8)
        self.assertLessEqual(seam['change'],seam['limit'])
        # The incoming take starts 5 frames ahead: nothing closer exists, so four frames are laid between.
        ahead=self.survey('j',[108+2*k for k in range(30)])
        cut=edit.plan_cut([a,ahead],loop=False)
        seam=cut['seams'][0]
        self.assertEqual((seam['action'],seam['frames']),('bridge',4))
        self.assertEqual([p[0] for p in cut['pieces']],['clip','bridge','clip'])
        self.assertEqual(cut['frames'],40+4+30)
        self.assertEqual(edit.plan_cut([a,ahead],loop=False,smooth=False)['seams'][0]['action'],'none')
        # Separately started takes are a planned cut and are left alone.
        self.assertEqual(edit.plan_cut([a,ahead],loop=False,continuous=False)['seams'][0]['action'],'cut')
        # Render the bridge and measure it: every step across the seam is now smaller than the jump was.
        files=[self.root/'a.mp4',self.root/'j.mp4']
        parts=[]
        for k,piece in enumerate(cut['pieces']):
            part=self.root/f'p{k}.mp4'
            parts.append(part)
            self.assertEqual(edit.render_piece(piece,files,part,160,90),
                             piece[5] if piece[0]=='bridge' else piece[3]-piece[2]+1)
        (self.root/'list.txt').write_text(''.join(f'file {p.name}\n' for p in parts))
        finish.encode('-f','concat','-safe',1,'-i',self.root/'list.txt','-c','copy',self.root/'joined.mp4')
        joined=edit.survey(self.root/'joined.mp4',direct.require)
        self.assertEqual(len(joined['grey']),74)
        self.assertLess(max(joined['diffs'][39:44]),.75*seam['raw'])

    def test_lull_across_a_seam_is_ramped(self):
        self.assertEqual(edit.ramp_positions(39)[0],0.0)
        positions=edit.ramp_positions(39)
        self.assertEqual(positions[-1],38.0)
        self.assertIn(len(positions),(21,22))                                  # 39 frames play in about 21
        steps=np.diff(positions)
        self.assertLessEqual(steps.max(),2.0+1e-9)
        self.assertTrue(1.0<steps[0]<1.5 and 1.0<steps[-1]<=2.0)               # eased in and out
        self.assertIsNone(edit.lull([12.0]*30,[12.0]*30,12.0))
        self.assertIsNone(edit.lull([12.0]*20+[3.0]*14,[12.0]*30,12.0))        # a take coming to rest is not a lull
        self.assertEqual(edit.lull([12.0]*20+[3.0]*14,[3.0]*20+[12.0]*20,12.0),(14,20))
        # A real pair of clips: the subject slows to a crawl at the end of one and the start of the next.
        slow_out=[20+4*k for k in range(40)]+[177+k for k in range(16)]
        slow_in=[193+k for k in range(14)]+[207+4*k for k in range(40)]
        a,b=self.survey('a',slow_out),self.survey('b',slow_in)
        cut=edit.plan_cut([a,b],loop=False)
        kinds=[p[0] for p in cut['pieces']]
        self.assertEqual(kinds,['clip','ramp','clip'])
        ramp=cut['pieces'][1]
        self.assertGreaterEqual(ramp[3]-ramp[2]+1+ramp[6]-ramp[5]+1,edit.RAMP_MIN)
        self.assertLess(len(ramp[7]),ramp[3]-ramp[2]+1+ramp[6]-ramp[5]+1)
        self.assertEqual([p[0] for p in edit.plan_cut([a,b],loop=False,ramp=False)['pieces']],['clip','clip'])
        made=edit.render_piece(ramp,[self.root/'a.mp4',self.root/'b.mp4'],self.root/'ramp.mp4',160,90)
        self.assertEqual(made,len(ramp[7]))
        self.assertEqual(len(edit.survey(self.root/'ramp.mp4',direct.require)['grey']),made)

    def test_slow_opening_is_brought_up_to_pace(self):
        steady=[(3.0,.8)]*140
        self.assertIsNone(edit.slow_start(steady))
        self.assertIsNone(edit.slow_start([(1.0,.8)]*20+[(3.0,.8)]*120))          # too brief to matter
        self.assertIsNone(edit.slow_start([(1.0,.1)]*50+[(3.0,.1)]*100))          # the measurement is not trusted
        lead,positions=edit.slow_start([(1.0,.8)]*48+[(3.0,.8)]*96)
        self.assertTrue(40<=lead<=50)
        self.assertEqual((positions[0],positions[-1]),(0.0,float(lead)))
        self.assertTrue(lead/2-1<=len(positions)-1<=lead/2+2)                     # sped up, and never past twice
        self.assertLessEqual(max(np.diff(positions)),edit.EVEN_SPEED+1e-9)
        # A real clip: the scene slides 1 px a frame for two seconds, then 3 px a frame.
        xs=[20+k for k in range(48)]+[68+3*k for k in range(96)]
        take=self.survey('w',xs,size=(320,180))
        pan=edit.scroll(take['grey'])
        self.assertLess(np.median([v for v,_ in pan[:40]]),.6*np.median([v for v,_ in pan[60:]]))
        other=self.survey('o',[356+3*k for k in range(40)],size=(320,180))
        cut=edit.plan_cut([take,other],loop=False,even=[0])
        self.assertEqual([p[0] for p in cut['pieces']],['ramp','clip','clip'])
        opening=cut['pieces'][0]
        self.assertEqual((opening[1],opening[2],opening[6]<opening[5]),(0,0,True))    # one take, from its first frame
        self.assertLess(len(opening[7]),.7*(opening[3]+1))
        self.assertEqual(cut['notes'][0]['kind'],'slow_start')
        self.assertEqual(cut['pieces'][1][2],opening[3]+1)                            # the rest follows at its own speed
        self.assertEqual(cut['frames'],len(opening[7])+(143-opening[3])+40)
        self.assertEqual([p[0] for p in edit.plan_cut([take,other],loop=False)['pieces']],['clip','clip'])
        made=edit.render_piece(opening,[self.root/'w.mp4',self.root/'o.mp4'],self.root/'opening.mp4',160,90)
        self.assertEqual(made,len(opening[7]))
        evened=edit.scroll(edit.survey(self.root/'opening.mp4',direct.require)['grey'])
        self.assertGreater(np.median([v for v,_ in evened]),1.5*np.median([v for v,_ in pan[:40]])/2)

    def test_loop_point_is_the_closest_frame(self):
        start=self.survey('a',[20+2*k for k in range(30)])
        # The last take passes the opening picture six frames before it ends, then runs on.
        end=self.survey('z',[-20+2*k for k in range(27)])
        self.assertAlmostEqual(edit.change(end['grey'][20],start['grey'][0]),0,delta=1.5)
        cut=edit.plan_cut([start,end],continuous=False)
        loop=cut['seams'][-1]
        self.assertTrue(loop['loop'])
        # Frame 20 is the opening picture itself, so the film ends one frame earlier and never shows it twice.
        self.assertEqual((loop['action'],loop['dropped_tail'],loop['dropped_head']),('trim',7,0))
        self.assertEqual(cut['spans'][1],[0,19])
        self.assertLess(loop['change'],loop['raw'])
        self.assertEqual(edit.best_join(end['grey'][:27],start['grey'][:1],24,lead=0)[:2],(6,0))

    def test_a_nearer_pair_that_still_jumps_is_bridged(self):
        def take(name,levels):
            frames=[np.full((180,320),v,np.uint8) for v in levels]
            return dict(name=name,grey=frames,colour=[edit.palette(np.dstack([f]*3)) for f in frames],
                        diffs=[edit.change(a,b) for a,b in zip(frames,frames[1:])])
        # Brightness stands in for position. The outgoing take overshoots and settles back, the incoming one
        # starts 30 away. The nearest pair is 17 apart: inside the limit, yet more than half the jump remains.
        a=take('a',[12*k for k in range(13)]+[137,131])
        b=take('b',[161+12*k for k in range(7)])
        seam=edit.plan_cut([a,b],loop=False)['seams'][0]
        self.assertEqual((seam['raw'],seam['change'],seam['limit']),(30.0,17.0,18.0))
        self.assertEqual((seam['action'],seam['dropped_tail'],seam['frames']),('bridge',2,4))

    def test_material_change_point(self):
        import cv2 as cv
        def picture(colour):
            return edit.palette(np.full((90,160,3),colour,np.uint8))
        blue,amber=(160,60,20),(30,160,230)
        frames=[picture(blue)]*20+[picture(tuple(int(b+(a-b)*k/10) for a,b in zip(amber,blue))) for k in range(10)]+[picture(amber)]*18
        at=edit.change_point(frames)
        self.assertTrue(24<=at<=30)
        self.assertIsNone(edit.change_point([picture(blue)]*40))

    def test_portrait_follows_the_mark_and_prop(self):
        colours=[edit.colour_of('#E34234'),edit.colour_of('#C8102E')]
        self.assertIsNone(edit.colour_of('#808080'))
        self.assertIsNone(edit.colour_of('red'))
        xs=[20+1.1*k for k in range(72)]
        self.clip(self.root/'run.mp4',xs,size=(320,180))
        import cv2 as cv
        cap=cv.VideoCapture(str(self.root/'run.mp4'))
        track=[]
        while True:
            ok,image=cap.read()
            if not ok:
                break
            track.append(edit.blobs(image,colours))
        cap.release()
        seen=edit.trace(track)
        self.assertGreater(sum(m is not None for m,_ in seen),.9*len(seen))
        self.assertGreater(sum(q is not None for _,q in seen),.8*len(seen))
        windows,confidence=edit.follow(track,16/9)
        self.assertGreater(confidence,.9)
        for k in (5,36,66):
            mark,ball=2*xs[k]/320,(2*xs[k]+320/3)/320
            centre,width=windows[k]
            self.assertLessEqual(centre-width/2,mark+.02)        # the mark and the prop are both in the window
            self.assertGreaterEqual(centre+width/2,min(1.0,ball)-.02)
            self.assertGreaterEqual(width,9/16-1e-6)
        self.assertGreater(windows[66][0],windows[5][0]+.1)      # and the window travels with them
        self.assertLess(max(abs(a[0]-b[0]) for a,b in zip(windows,windows[1:])),.03)
        # Nothing to track: no confidence, so the export falls back to the fitted frame.
        self.assertEqual(edit.follow([[] for _ in range(40)],16/9)[1],0.0)
        # Render the followed window at a small size and find the mark near the middle of the picture.
        finish.encode('-y','-i',self.root/'run.mp4','-vf','scale=320:180,'+edit.TAGS,'-c:v','libx264','-preset','ultrafast',
                      '-crf',10,'-pix_fmt','yuv420p',self.root/'wide-small.mp4')
        self.assertEqual(edit.render_tall(self.root/'wide-small.mp4',self.root/'tall-small.mp4',windows,w=90,h=160),72)
        video=finish.probe(self.root/'tall-small.mp4')[0]
        self.assertEqual((video['width'],video['height'],int(video['nb_frames'])),(90,160,72))
        cap=cv.VideoCapture(str(self.root/'tall-small.mp4'))
        cap.set(cv.CAP_PROP_POS_FRAMES,36)
        ok,image=cap.read()
        cap.release()
        found=edit.blobs(image,colours,width=90)
        self.assertTrue(found and any(.2<=b[1]<=.8 and .3<=b[2]<=.7 for b in found))

    def test_measured_export_end_to_end(self):
        if os.getenv('CRAFT_EXPORT_TEST')!='1':
            self.skipTest('Full-size render. Set CRAFT_EXPORT_TEST=1.')
        self.brief.update(anchor_color='#E34234',driver_color='#C8102E',seconds=3,
                          image=dict(provider='host'),video=dict(provider='host'))
        self.setup_plan()
        made=self.root/'made'; made.mkdir()
        runs=dict(clip1=([20+2*k for k in range(80)],0),bridge1=([178+2*k for k in range(72)],10),
                  clip2=([320+2*k for k in range(80)],0),bridge2=([504+2*k for k in range(78)],0),
                  clip3=([660+2*k for k in range(76)],0),bridge3=([812+2*k for k in range(73)],0))
        while self.status()['scope'] not in ('done','stopped'):
            state=self.status()
            self.generate()
            for name in state['proposed']:
                if name in runs:
                    xs,hold=runs[name]
                    self.clip(made/(name+'.mp4'),xs,size=(320,180),hold=hold,tracked=True)
                    craft.attach(self.root,self.p,self.q,name,made/(name+'.mp4'))
                else:
                    Image.new('RGB',(160,90),'teal').save(made/(name+'.png'))
                    craft.attach(self.root,self.p,self.q,name,made/(name+'.png'))
                craft.decide(self.root,self.p,self.q,name,'accept','Fixture.',cycle='c',handoff='h',loop='l')
        self.assertEqual(self.status()['scope'],'done')
        clips=craft.timeline(self.root,self.p,self.q)
        names=[c.stem.rsplit('-',1)[0] for c in clips]
        cut=finish.export(self.root,self.p,clips,names=names)
        report=json.loads((self.root/'edit.json').read_text())
        self.assertEqual(report['frames'],cut['frames'])
        self.assertEqual(report['music']['region'],'Japan')
        self.assertAlmostEqual(report['music']['measured']['lufs'],-15,delta=1)
        self.assertEqual(report['notes'][0]['take'],'bridge1')            # its held tail was trimmed
        self.assertEqual(len(report['accents']),3)
        for name,(w,h) in (('wide',(1920,1080)),('tall',(1080,1920))):
            video,audio=finish.probe(self.root/(name+'.mp4'))
            self.assertEqual((video['width'],video['height'],int(video['nb_frames'])),(w,h,cut['frames']))
            self.assertEqual((video['pix_fmt'],video['color_range'],audio['codec_name']),('yuv420p','tv','aac'))
            self.assertEqual(json.loads((self.root/(name+'.frames.json')).read_text())['frame_count'],cut['frames'])
        self.assertEqual(report['portrait']['mode'],'follow')
        self.assertGreater(report['portrait']['follow']['confidence'],.9)
        self.assertEqual(report['needs_attention'],[s['seam']+': '+s['note'] for s in report['seams'] if not s['ok']])

    def test_modified_plan_and_verdict(self):
        self.p['shots'][0]['seconds']=5
        with self.assertRaises(direct.InputError):
            self.status()

    def test_lock(self):
        with craft.exclusive(self.root),self.assertRaises(FileExistsError):
            with craft.exclusive(self.root):
                self.fail()

    def test_trial_retake_and_batch(self):
        def frame(spec,prompt,seed,dest,master=None):
            Image.new('RGB',(320,180),'navy').save(dest)
        def film(spec,args,dest):
            finish.encode('-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=4',
                          '-c:v','libx264','-preset','ultrafast',dest)
        with patch.object(craft,'still',side_effect=frame),patch.object(craft,'animate',side_effect=film) as gen:
            for name in ('master','key1'):
                self.generate()
                self.assertEqual(self.status()['scope'],'blocked')
                self.review(name)
            self.assertEqual(list(self.status()['proposed']),['clip1'])
            self.generate()
            self.review('clip1','anchor,material')
            self.assertIsNone(self.status()['approval'])
            craft.revise(self.p,self.q,'clip1','Make the red mark part of the glaze.')
            self.generate()
            takes=self.q['takes']['clip1']
            self.assertNotEqual(takes[0]['seed'],takes[1]['seed'])
            self.assertEqual(takes[0]['state'],'revised')
            self.assertFalse(takes[0]['checks']['anchor'])
            self.assertEqual(len(takes[-1]['sample_times']),96)
            self.assertEqual(len(takes[-1]['review_pages']),6)
            self.review('clip1')
            self.generate()
            self.review('key2')
            self.review('key3')
            self.assertEqual(self.status()['scope'],'batch')
            self.generate()
            self.assertEqual(gen.call_count,4)
            self.review('clip2')
            self.review('clip3')
            self.assertEqual(self.status()['scope'],'done')
            clips=[craft.checked(self.root,self.q,'clip'+str(i)) for i in (1,2,3)]
            if os.getenv('CRAFT_EXPORT_TEST')=='1':
                finish.export(self.root,self.p,clips,timing='beats')   # the fixed grid
                for name in ('wide','tall'):
                    streams=finish.probe(self.root/(name+'.mp4'))
                    self.assertEqual(int(streams[0]['nb_frames']),288)
                    self.assertEqual(streams[1]['codec_name'],'aac')
                beats=json.loads((self.root/'beats.json').read_text())
                self.assertEqual([b['frame'] for b in beats if b['cut']],[0,96,192])
            clips[-1].write_bytes(b'changed')
            with self.assertRaises(direct.InputError):
                craft.checked(self.root,self.q,'clip3')
