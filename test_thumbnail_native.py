"""Readable typography and concise thumbnail artwork generation."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageChops
from thumbnail_design import complete_thumbnail_prompt, generate_thumbnail, art_direction


class ThumbnailTests(unittest.TestCase):
    def test_prompt_is_concise_subject_specific_and_does_not_request_letters(self):
        prompt = complete_thumbnail_prompt('An anxious adult notices strings pulling one wrist.',
                                          'WHO CONTROLS YOU?', 'episode-a')
        self.assertIn('An anxious adult', prompt)
        self.assertIn('Deep crimson and black', prompt)
        self.assertNotIn('WHO CONTROLS YOU', prompt)
        self.assertLess(len(prompt.split()), 120)
        self.assertIn('Upper quarter stays uncluttered', prompt)
        self.assertIn('large expressive subject', prompt)
        self.assertIn('bright ivory highlights', prompt)
        self.assertIn('Complete finished scene', prompt)
        self.assertNotIn('added separately', prompt)
        self.assertEqual(art_direction('episode-a'), art_direction('episode-a'))

    def test_topic_action_precedes_style_and_text_remains_out_of_art(self):
        visual='An adult spots a hidden string pulling a handshake.'
        prompt=complete_thumbnail_prompt(visual,'WHO CONTROLS YOU?','fresh')
        self.assertTrue(prompt.startswith(visual))
        self.assertLess(prompt.index('handshake'),prompt.index('Deep crimson'))
        self.assertIn('lower two-thirds',prompt)
        self.assertNotIn('WHO CONTROLS YOU',prompt)

    def test_visual_relationship_in_later_sentence_is_preserved(self):
        prompt = complete_thumbnail_prompt(
            'An anxious adult holds a golden mask. A confident shadow pulls its strings.',
            'WHO CONTROLS YOU?', 'episode-b')
        self.assertIn('A confident shadow pulls its strings', prompt)
        self.assertIn('one oversized clue', prompt.lower())

    def test_each_topic_preserves_its_visual_anchor_in_the_short_artwork_brief(self):
        from video_packaging import artwork_candidate
        topics = json.loads(Path('history_topics.json').read_text())
        prompts = []
        for topic in topics:
            visual = artwork_candidate('Too short', topic)
            prompt = complete_thumbnail_prompt(visual, 'WHO CONTROLS YOU?', topic['id'])
            self.assertIn(topic['thumbnail_anchor'], prompt)
            self.assertNotIn('chess', prompt.lower())
            self.assertLess(len(prompt.split()), 120)
            prompts.append(prompt)
        self.assertEqual(len(set(prompts)), len(topics))

    def test_each_current_topic_starts_with_a_visible_face_and_preserves_its_clue(self):
        topics = json.loads(Path('history_topics.json').read_text())
        for topic in topics:
            visual = topic['thumbnail_visual_story']
            self.assertIn('face', visual.split(',')[0])
            self.assertIn(topic['thumbnail_anchor'], visual)
            prompt = complete_thumbnail_prompt(visual, 'WHO CONTROLS YOU?', topic['id'])
            self.assertIn(visual, prompt)
            self.assertIn('visible eyes and expression', prompt)

    def test_mobile_composition_keeps_topic_clue_large_and_background_simple(self):
        prompt=complete_thumbnail_prompt('An adult spots a hidden string pulling a handshake.', 'WHO CONTROLS YOU?', 'new')
        self.assertIn('face occupies one-third',prompt)
        self.assertIn('One oversized clue beside the face',prompt)
        self.assertIn('near-black empty background',prompt)
        self.assertTrue(prompt.startswith('An adult spots a hidden string pulling a handshake.'))
        self.assertNotIn('WHO CONTROLS YOU?',prompt)

    def test_artwork_fills_the_frame_without_a_blurred_inset_card(self):
        from thumbnail_design import headline_safe_artwork
        original=Image.new('RGB',(1344,768),'#740b12')
        output=headline_safe_artwork(original)
        self.assertEqual(output.size,(1920,1080))
        self.assertEqual(output.getpixel((10,600)),output.getpixel((960,600)))
        self.assertIn('New mysterious illustrated character',complete_thumbnail_prompt('A hand cuts a pulling string','WHO CONTROLS YOU?','test'))

    def test_export_has_exact_type_mobile_preview_and_episode_seed(self):
        story = dict(title='Dark Psychology: Spot Manipulation',thumbnail_prompt='An anxious adult notices strings pulling one wrist',
                     thumbnail_text='WHO CONTROLS YOU?')
        def generate(prompt, path, **kwargs):
            self.assertFalse(kwargs.get('allow_text', False))
            self.assertEqual(kwargs['style'], 'dark-graphic')
            self.assertTrue(kwargs['preserve_subject'])
            self.assertEqual((kwargs['width'],kwargs['height']), (1344,768))
            Image.new('RGB', (1344,768), (100,120,140)).save(path)
        with tempfile.TemporaryDirectory() as temp, patch('image_cpu.generate', side_effect=generate) as model:
            root = Path(temp)
            target = generate_thumbnail(story, root, 'episode-a')
            first = model.call_args.kwargs['seed']
            with Image.open(target) as image:
                self.assertEqual(image.size, (1920,1080))
                # White/yellow glyphs must be visible over the constant artwork.
                pixels = list(image.getdata())
                self.assertGreater(sum(r>210 and g>190 and b<140 for r,g,b in pixels), 500)
            with Image.open(root/'thumbnail-mobile.jpg') as mobile:
                self.assertEqual(mobile.size, (320,180))
            manifest = json.loads((root/'thumbnail-design.json').read_text())
            self.assertEqual(manifest['text'], 'WHO CONTROLS YOU?')
            self.assertEqual(manifest['text_mode'], 'composited-exact')
            self.assertNotIn('character_pose', manifest)
            self.assertNotIn('character_sha256', manifest)
            self.assertEqual(manifest['artwork_mode'], 'single-generated-scene')
            self.assertEqual(manifest['version'], 'mysterious-topic-poster-v13')
            self.assertEqual(manifest['generation_size'], [1344,768])
            self.assertEqual(manifest['export_size'], [1920,1080])
            generate_thumbnail(story, root, 'episode-b')
            self.assertNotEqual(first, model.call_args.kwargs['seed'])

    def test_safety_retry_keeps_thumbnail_character_after_five_rejections(self):
        import types
        import image_cpu
        from unittest.mock import Mock
        rejected=types.SimpleNamespace(nsfw_content_detected=[True],images=[])
        accepted=types.SimpleNamespace(nsfw_content_detected=[False],images=[Image.new('RGB',(256,256),'red')])
        model=Mock(side_effect=[rejected]*5+[accepted])
        torch=types.SimpleNamespace(set_num_threads=lambda _:None,
            Generator=lambda **kwargs:types.SimpleNamespace(manual_seed=lambda seed:seed))
        with tempfile.TemporaryDirectory() as temp,patch.object(image_cpu,'_pipeline',model),patch.dict(
                'sys.modules',{'torch':torch,'diffusers':types.SimpleNamespace(
                    DiffusionPipeline=object,DPMSolverMultistepScheduler=object)}):
            image_cpu.generate('A worried adult face lifting a golden mask',Path(temp)/'thumb.png',
                               style='dark-graphic',preserve_subject=True,width=256,height=256)
        self.assertEqual(model.call_count,6)
        for call in model.call_args_list:
            self.assertIn('adult face',call.kwargs['prompt'])
            self.assertNotIn('Unoccupied historical site',call.kwargs['prompt'])

    def test_diffusion_allows_letters_only_for_thumbnail_requests(self):
        import types
        import image_cpu
        from unittest.mock import Mock
        model=Mock(return_value=types.SimpleNamespace(
            nsfw_content_detected=[False],images=[Image.new('RGB',(256,256),'yellow')]))
        torch=types.SimpleNamespace(set_num_threads=lambda _:None,
            Generator=lambda **kwargs:types.SimpleNamespace(manual_seed=lambda seed:seed))
        with tempfile.TemporaryDirectory() as temp,patch.object(image_cpu,'_pipeline',model),patch.dict(
                'sys.modules',{'torch':torch,'diffusers':types.SimpleNamespace(
                    DiffusionPipeline=object,DPMSolverMultistepScheduler=object)}):
            image_cpu.generate('Bright image with WHY FOLLOW HIM?',Path(temp)/'thumb.png',allow_text=True,seed=123)
            sent=model.call_args.kwargs
            self.assertNotIn('text, letters',sent['negative_prompt'])
            self.assertIn('misspelled words',sent['negative_prompt'])
            self.assertEqual(sent['generator'],123)
            image_cpu.generate('3D storybook scene',Path(temp)/'3d.png',allow_text=True,style='storybook-3d',width=1344,height=768)
            self.assertNotIn('3D render',model.call_args.kwargs['negative_prompt'])
            self.assertNotIn('CGI',model.call_args.kwargs['negative_prompt'])
            self.assertEqual((model.call_args.kwargs['width'],model.call_args.kwargs['height']), (1344,768))
            image_cpu.generate('Text-free video scene',Path(temp)/'scene.png')
            self.assertIn('text, letters',model.call_args.kwargs['negative_prompt'])
            self.assertIn('3D render',model.call_args.kwargs['negative_prompt'])
