import tempfile
import copy
import unittest
from pathlib import Path
from PIL import Image
from video_packaging import artwork_candidate, choose_package, description_parts, request_package
from thumbnail_design import hook_layout, render_thumbnail


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.topic = {'search_phrase': 'Great Pyramid of Giza', 'category': 'Ancient Egypt',
                      'facts': ['The Giza pyramid complex preserves ancient stone monuments.'],
                      'sources': ['https://whc.unesco.org/en/list/86/'], 'thumbnail_anchor': 'limestone blocks',
                      'thumbnail_visual_story': 'A narrow dark seam between colossal fitted limestone blocks dominates the right foreground, with one small human figure for scale',
                      'thumbnail_forbidden_terms': ['pyramid']}
        self.story = {'title': 'Draft', 'scenes': [{'summary': 'Limestone blocks remain'}]}
        self.payload = {
            'option_a': {'title': 'Great Pyramid of Giza: What the Stonework Tells Us',
                         'thumbnail_text': 'HOW WAS IT BUILT?',
                         'thumbnail_prompt': 'Ancient Egyptian limestone blocks on the right, one sunlit construction detail and open dark space on the left, no written letters.'},
            'option_b': {'title': 'The Shocking Great Pyramid of Giza Secret Exposed',
                         'thumbnail_text': 'WHAT WAS HIDDEN?',
                         'thumbnail_prompt': 'Limestone blocks fill the right side in natural light, with empty dark space on the left, no text.'},
            'option_c': {'title': 'Great Pyramid of Giza and the Questions Its Stones Raise',
                         'thumbnail_text': 'WHY THESE STONES?',
                         'thumbnail_prompt': 'Limestone blocks and a deep stone seam appear at right, dark open desert foreground at left, no letters.'},
            'description_intro': 'The Great Pyramid of Giza still raises questions about ancient Egyptian building. This documentary examines its surviving stonework.',
            'description_details': 'We follow the visible remains, the larger Memphis necropolis and the limits of the surviving evidence. Where the record is uncertain, the narration says so.',
            'tags': ['Giza pyramid', 'Egyptian pyramids', 'unrelated trending topic']}

    def test_generation_schema_enforces_subject_and_title_lengths_for_every_topic(self):
        import json
        import re
        topics = json.loads(Path('history_topics.json').read_text())
        for topic in topics:
            def ask(prompt, limit, schema):
                pattern = schema['properties']['option_a']['properties']['title']['pattern']
                title = topic['search_phrase'] + ': Evidence and Open Questions'
                self.assertIsNotNone(re.fullmatch(pattern, title))
                self.assertIsNone(re.fullmatch(pattern, 'An unrelated historical documentary title'))
                self.assertIsNone(re.fullmatch(pattern, topic['search_phrase'] + 'x' * 76))
                if len(topic['search_phrase']) < 35:
                    self.assertIsNone(re.fullmatch(pattern, topic['search_phrase']))
                raise RuntimeError('schema inspected')
            with self.assertRaisesRegex(RuntimeError, 'schema inspected'):
                request_package(copy.deepcopy(self.story), topic, ask)

    def test_generation_hook_schema_limits_question_words_and_character_count(self):
        import re
        def ask(prompt, limit, schema):
            pattern = schema['properties']['option_a']['properties']['thumbnail_text']['pattern']
            for text in ('HOW DID AIR FLOW?', 'WHY BUILD BELOW?', 'WHERE DID WATER GO?'):
                self.assertIsNotNone(re.fullmatch(pattern, text))
                self.assertLessEqual(len(text), 30)
            for text in ('This is a statement', 'HOW DID AIR FLOW', 'WHY DID EVERYONE GO FAR BELOW GROUND?'):
                self.assertIsNone(re.fullmatch(pattern, text))
            return copy.deepcopy(self.payload)
        request_package(copy.deepcopy(self.story), self.topic, ask)

    def test_metadata_frontloads_subject_and_rejects_clickbait(self):
        result = choose_package(self.story, self.topic, self.payload)
        self.assertTrue(result['title'].startswith('Great Pyramid of Giza'))
        self.assertNotIn('Shocking', result['title'])
        self.assertIn('Great Pyramid of Giza', result['description'].splitlines()[0])
        self.assertNotIn(self.topic['sources'][0], result['description'])
        self.assertNotIn('Sources and further reading:', result['description'])
        self.assertEqual(result['tags'][0], self.topic['search_phrase'])
        self.assertLessEqual(len(result['tags']), 12)
        self.assertNotIn('unrelated trending topic', result['tags'])
        self.assertTrue(result['thumbnail_prompt'].startswith(self.topic['thumbnail_visual_story']))
        self.assertLessEqual(len(result['thumbnail_prompt'].split()), 60)

    def test_rejects_unrelated_title_and_bad_opening(self):
        self.payload['option_a']['title'] = 'A Hidden Secret Nobody Wants You to Discover Today'
        self.payload['option_c']['title'] = 'An Unrelated Story About Ancient Sites and Objects'
        with self.assertRaisesRegex(ValueError, 'No accurate'):
            choose_package(self.story, self.topic, self.payload)

    def test_rejects_vague_or_unanchored_thumbnail_question(self):
        self.payload['option_a']['thumbnail_text'] = 'WHAT HAPPENED?'
        self.payload['option_c']['thumbnail_text'] = 'WHAT IS THIS?'
        with self.assertRaisesRegex(ValueError, 'No accurate'):
            choose_package(self.story, self.topic, self.payload)

    def test_malformed_artwork_uses_curated_composition_without_retry(self):
        for prompt in ('A generic desert panorama with empty space on the left.',
                       'Limestone blocks ' + 'in sunlight ' * 30):
            with self.subTest(prompt=prompt):
                payload = copy.deepcopy(self.payload)
                for key in ('option_a', 'option_b', 'option_c'):
                    payload[key]['thumbnail_prompt'] = prompt
                calls = []
                def ask(*args):
                    calls.append(args)
                    return payload
                result = request_package(copy.deepcopy(self.story), self.topic, ask,
                    pause=lambda _: self.fail('Curated artwork should avoid retry'))
                self.assertEqual(len(calls), 1)
                self.assertTrue(result['thumbnail_prompt'].startswith(self.topic['thumbnail_visual_story']))
                self.assertNotIn('generic desert', result['thumbnail_prompt'])

    def test_curated_artwork_still_rejects_forbidden_elements(self):
        self.topic['thumbnail_visual_story'] = 'Limestone blocks beside a pyramid in sunlight with dark space on the left'
        for key in ('option_a', 'option_b', 'option_c'):
            self.payload[key]['thumbnail_prompt'] = 'Too short'
        with self.assertRaisesRegex(ValueError, 'forbidden visual element'):
            choose_package(self.story, self.topic, self.payload)

    def test_every_topic_has_a_valid_curated_artwork_fallback(self):
        import json
        for topic in json.loads(Path('history_topics.json').read_text()):
            with self.subTest(topic=topic['id']):
                prompt = artwork_candidate('', topic)
                self.assertTrue(25 <= len(prompt) <= 220)
                self.assertIn(topic['thumbnail_anchor'].casefold(), prompt.casefold())

    def test_thumbnail_is_wide_readable_and_small_enough(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = Path(temp)/'source.png', Path(temp)/'thumbnail.jpg'
            Image.new('RGB', (1024, 576), (194, 138, 69)).save(source)
            render_thumbnail(source, 'HOW WAS IT BUILT?', target, 'Ancient Egypt and pyramids')
            with Image.open(target) as image:
                self.assertEqual(image.size, (1920, 1080))
                # The contained original stays flat; only its surrounding backdrop is softened.
                self.assertEqual(image.getpixel((700,590)),image.getpixel((1200,590)))
                for low, high in image.crop((500,400,1400,900)).getextrema():
                    self.assertEqual(low, high)
                self.assertNotEqual(image.getpixel((900,360)),image.getpixel((900,20)))
                # No extra niche banner is drawn across the bottom.
                self.assertNotEqual(image.getpixel((10,1000)), (0,0,0))
            self.assertLess(target.stat().st_size, 2*1024*1024)

    def test_long_valid_question_wraps_and_renders(self):
        hook = 'WHERE WERE MONUMENTS BUILT?'
        lines, size = hook_layout(hook)
        self.assertGreaterEqual(size, 56)
        self.assertLessEqual(len(lines), 3)
        self.payload['option_a']['thumbnail_text'] = hook
        result = choose_package(self.story, self.topic, self.payload)
        self.assertEqual(result['thumbnail_text'], hook)
        with tempfile.TemporaryDirectory() as temp:
            source, target = Path(temp)/'source.png', Path(temp)/'thumbnail.jpg'
            Image.new('RGB', (1024, 576), (194, 138, 69)).save(source)
            render_thumbnail(source, hook, target)
            self.assertTrue(target.exists())

    def test_unrenderable_question_is_rejected_during_packaging(self):
        self.payload['option_a']['thumbnail_text'] = 'WHAT SUPERCALIFRAGILISTIC?'
        self.payload['option_c']['thumbnail_text'] = 'WHAT SUPERCALIFRAGILISTIC?'
        with self.assertRaisesRegex(ValueError, 'cannot fit at readable size'):
            choose_package(self.story, self.topic, self.payload)

    def test_rejected_metadata_is_corrected_without_replacing_script(self):
        bad = copy.deepcopy(self.payload)
        for key in ('option_a', 'option_b', 'option_c'):
            bad[key]['thumbnail_prompt'] = 'Limestone blocks with no pyramid in the image, dark joint at right.'
        prompts, pauses = [], []
        def ask(prompt, limit, schema):
            prompts.append(prompt)
            return bad if len(prompts) == 1 else self.payload
        scenes = copy.deepcopy(self.story['scenes'])
        result = request_package(self.story, self.topic, ask, pause=pauses.append)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(pauses, [60])
        self.assertIn('forbidden visual element', prompts[1])
        self.assertEqual(result['scenes'], scenes)
        self.assertNotIn('pyramid', result['thumbnail_prompt'].lower())

    def test_retries_are_bounded_and_never_accept_invalid_metadata(self):
        attempts, pauses = [], []
        def ask(prompt, limit, schema):
            attempts.append(prompt)
            return {**self.payload, 'description_intro': 'Shocking proof exposed'}
        original = copy.deepcopy(self.story)
        with self.assertRaisesRegex(ValueError, 'prohibited clickbait'):
            request_package(self.story, self.topic, ask, pause=pauses.append)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(pauses, [60, 60])
        self.assertEqual(self.story, original)

    def test_description_failures_recover_without_regenerating_story(self):
        payload = copy.deepcopy(self.payload)
        payload.update(description_intro='A different subject opens this otherwise long enough description. More historical evidence follows.',
                       description_details='Too short')
        scenes = copy.deepcopy(self.story['scenes'])
        result = request_package(self.story, self.topic, lambda *args: payload,
                                 pause=lambda _: self.fail('Unnecessary regeneration'))
        self.assertTrue(result['description'].startswith(self.topic['search_phrase']))
        self.assertIn(self.topic['facts'][0], result['description'])
        self.assertEqual(result['scenes'], scenes)

    def test_curated_descriptions_cover_every_topic(self):
        import json
        for topic in json.loads(Path('history_topics.json').read_text()):
            with self.subTest(topic=topic['id']):
                intro, details = description_parts({}, topic)
                self.assertTrue(80 <= len(intro) <= 400)
                self.assertTrue(80 <= len(details) <= 800)
                self.assertIn(topic['search_phrase'], intro.split(':')[0])
                for fact in topic['facts']:
                    self.assertIn(fact, details)

    def test_valid_description_is_preserved(self):
        self.assertEqual(description_parts(self.payload, self.topic),
            (self.payload['description_intro'], self.payload['description_details']))

    def test_successful_metadata_does_not_retry(self):
        calls = []
        def ask(prompt, limit, schema):
            calls.append(prompt)
            return self.payload
        request_package(self.story, self.topic, ask, pause=lambda _: self.fail('Unnecessary pause'))
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()

class VisualPromptTests(unittest.TestCase):
    def test_sanitization_preserves_visual_anchor_at_start(self):
        from image_cpu import safer_prompt
        scene = 'Close-up of fitted limestone blocks with a dark joint at Giza.'
        prompt = safer_prompt(scene)
        self.assertTrue(prompt.startswith(scene))
        self.assertIn('fully clothed', prompt)
        self.assertIn('no violence', prompt)

    def test_new_topic_rotation_and_symbolic_artwork(self):
        import json
        topics = json.loads(Path('history_topics.json').read_text())
        self.assertGreater(len(topics), 10)
        self.assertEqual(len({t['id'] for t in topics}), len(topics))
        self.assertTrue({'Machiavelli', 'The 48 Laws of Power', 'Dark power plays', 'Dark psychology', 'The Art of Seduction'} <= {t['category'] for t in topics})
        self.assertNotIn('giza-pyramids', {t['id'] for t in topics})
        for topic in topics:
            self.assertTrue(topic['facts'] and topic['sources'])
            self.assertIn(topic['thumbnail_anchor'], topic['thumbnail_visual_story'])
        visual = topics[0]['thumbnail_visual_story'].casefold()
        self.assertEqual(len({t['thumbnail_anchor'] for t in topics}), len(topics))
        self.assertEqual(len({t['thumbnail_visual_story'] for t in topics}), len(topics))
        for topic in topics:
            self.assertNotIn('chess', topic['thumbnail_visual_story'].lower())
            self.assertLessEqual(len(topic['thumbnail_visual_story']), 220)
        for invented in ['hidden chamber', 'statue', 'treasure', 'wizard']:
            self.assertNotIn(invented, visual)

class RuntimePackagingRecoveryTests(unittest.TestCase):
    def setUp(self):
        fixture=PackagingTests();fixture.setUp()
        self.story=fixture.story;self.topic=fixture.topic;self.payload=fixture.payload

    def test_runtime_schema_failure_retries_packaging_without_regenerating_story(self):
        from unittest.mock import Mock
        from story_cpu import ScriptValidationError
        before=copy.deepcopy(self.story)
        ask=Mock(side_effect=[ScriptValidationError('maxLength field description_intro actual_length 401'),copy.deepcopy(self.payload)])
        result=request_package(self.story,self.topic,ask,pause=lambda _:None)
        self.assertEqual(ask.call_count,2)
        self.assertIn('actual_length 401',ask.call_args.args[0])
        self.assertEqual(self.story['scenes'],before['scenes'])

    def test_packaging_does_not_retry_runtime_or_configuration_failures(self):
        from unittest.mock import Mock
        from story_cpu import StoryGenerationError
        ask=Mock(side_effect=StoryGenerationError('CPU runtime unavailable'))
        with self.assertRaises(StoryGenerationError):request_package(self.story,self.topic,ask,pause=lambda _:None)
        ask.assert_called_once()
