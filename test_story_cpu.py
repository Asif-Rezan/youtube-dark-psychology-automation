import hashlib
import json
import os
import re
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import story_cpu as s
import workflow as w


@patch.dict(os.environ, {'TEXT_BACKEND': 'qwen-local', 'STORY_MODEL': s.MODEL_ID})
class QwenTests(unittest.TestCase):
    def payload(self):
        return {'model': s.MODEL_ID, 'messages': [{'role': 'user', 'content': 'private narration'}],
            'response_format': {'type': 'json_schema', 'json_schema': {'schema': {
                'type': 'object', 'properties': {'ready': {'type': 'boolean'}},
                'required': ['ready'], 'additionalProperties': False}}},
            'max_completion_tokens': 256}

    def result(self, content='{"ready":true}', finish='stop'):
        return {'choices': [{'finish_reason': finish, 'message': {'content': content}}]}

    def model(self, **kwargs):
        return Mock(tokenize=Mock(return_value=[1]), **kwargs)

    def test_local_generation_constrains_and_validates_original_schema(self):
        model = self.model(create_chat_completion=Mock(return_value=self.result()))
        payload = self.payload()
        original = json.dumps(payload)
        with patch.object(s, 'load_model', return_value=model), patch('requests.post') as post:
            self.assertEqual(w.request_text('chat/completions', payload), self.result())
        post.assert_not_called()
        self.assertEqual(json.dumps(payload), original)
        sent = model.create_chat_completion.call_args.kwargs
        self.assertEqual(sent['response_format'], {'type': 'json_object',
            'schema': payload['response_format']['json_schema']['schema']})
        self.assertNotIn('reasoning_effort', sent)
        self.assertIn('JSON Schema', sent['messages'][-1]['content'])

    def test_repair_prompts_have_distinct_reproducible_seeds_and_explicit_seed_is_honored(self):
        model=self.model(create_chat_completion=Mock(return_value=self.result()))
        with patch.object(s,'load_model',return_value=model):
            first=self.payload();s.request_story('chat/completions',first)
            a=model.create_chat_completion.call_args.kwargs['seed']
            s.request_story('chat/completions',first)
            self.assertEqual(a,model.create_chat_completion.call_args.kwargs['seed'])
            first['messages'][0]['content']+=' Repair pass 2: avoid rejected clickbait.'
            s.request_story('chat/completions',first)
            self.assertNotEqual(a,model.create_chat_completion.call_args.kwargs['seed'])
            first['seed']=42;s.request_story('chat/completions',first)
            self.assertEqual(model.create_chat_completion.call_args.kwargs['seed'],42)

    def test_schema_retry_reports_field_and_measured_length_to_model(self):
        payload=self.payload()
        payload['response_format']['json_schema']['schema']['properties']['ready']={'type':'string','maxLength':4}
        model=self.model(create_chat_completion=Mock(side_effect=[self.result('{"ready":"too long"}'),self.result('{"ready":"yes"}')]))
        with patch.object(s,'load_model',return_value=model):s.request_story('chat/completions',payload)
        feedback=model.create_chat_completion.call_args.kwargs['messages'][-1]['content']
        self.assertIn('maxLength',feedback);self.assertIn('actual_length',feedback);self.assertIn('ready',feedback)

    def test_invalid_type_extra_fields_and_truncation_never_accepted(self):
        for content, finish in [('{"ready":"yes"}', 'stop'),
                                ('{"ready":true,"extra":1}', 'stop'),
                                ('private broken output', 'stop'),
                                ('{"ready":true}', 'length')]:
            with self.subTest(content=content, finish=finish):
                model = self.model(create_chat_completion=Mock(return_value=self.result(content, finish)))
                with patch.object(s, 'load_model', return_value=model), patch('builtins.print') as output:
                    with self.assertRaisesRegex(s.StoryGenerationError, 'three attempts') as caught:
                        s.request_story('chat/completions', self.payload())
                self.assertEqual(model.create_chat_completion.call_count, 3)
                self.assertNotIn(content, str(caught.exception))
                self.assertNotIn('private broken output', str(output.call_args_list))

    def test_invalid_json_can_recover_on_same_local_model(self):
        model = self.model(create_chat_completion=Mock(side_effect=[self.result('{}'), self.result()]))
        with patch.object(s, 'load_model', return_value=model):
            s.request_story('chat/completions', self.payload())
        self.assertEqual(model.create_chat_completion.call_count, 2)

    def test_context_overflow_stops_before_inference(self):
        model = self.model()
        model.tokenize.return_value = [1] * s.CONTEXT_TOKENS
        with patch.object(s, 'load_model', return_value=model):
            with self.assertRaisesRegex(s.StoryGenerationError, 'context budget'):
                s.request_story('chat/completions', self.payload())
        model.create_chat_completion.assert_not_called()

    def test_large_history_is_omitted_without_truncating_required_prompt_or_output(self):
        model = self.model(create_chat_completion=Mock(return_value=self.result()))
        model.tokenize.side_effect=lambda content,**kwargs: list(content)
        payload=self.payload()
        payload['optional_context']=['private old plot '*2000,'Newest short title']
        original=json.loads(json.dumps(payload))
        with patch.object(s,'load_model',return_value=model),patch('builtins.print') as output:
            s.request_story('chat/completions',payload)
        sent=model.create_chat_completion.call_args.kwargs
        self.assertEqual(payload,original)
        self.assertEqual(sent['max_tokens'],256)
        self.assertEqual(sent['messages'][0],payload['messages'][0])
        self.assertIn('Newest short title',sent['messages'][-2]['content'])
        self.assertNotIn('private old plot',str(sent['messages']))
        self.assertNotIn('private old plot',str(output.call_args_list))
        total=sum(len(m['content'].encode())+16 for m in sent['messages'])+32+sent['max_tokens']
        self.assertLessEqual(total,s.CONTEXT_TOKENS)

    def test_full_context_window_can_generate_without_optional_history(self):
        model=self.model(create_chat_completion=Mock(return_value=self.result()))
        model.tokenize.side_effect=lambda content,**kwargs: list(content)
        payload=self.payload()
        # Calculate the required budget using the same conservative chat overhead.
        schema=payload['response_format']['json_schema']['schema']
        schema_message='Return only JSON matching this schema. Do not add commentary or markdown. JSON Schema: '+json.dumps(schema)
        fixed=len(schema_message.encode())+16+16+32+256
        payload['messages'][0]['content']='x'*(s.CONTEXT_TOKENS-fixed)
        payload['optional_context']=['History that cannot fit']
        with patch.object(s,'load_model',return_value=model):
            s.request_story('chat/completions',payload)
        self.assertEqual(len(model.create_chat_completion.call_args.kwargs['messages']),2)

    def test_history_projection_discards_large_and_unrelated_fields(self):
        history=[{'title':'Recent title','plot':'summary '*10000,'topic_id':'topic',
                  'narration':'private script '*20000,'token':'private credential'},None]
        entries=w.story_history_context(history)
        self.assertEqual(len(entries),1)
        entry=json.loads(entries[0])
        self.assertEqual(set(entry),{'title','plot','topic_id'})
        self.assertLessEqual(len(entry['plot']),400)
        self.assertNotIn('private',entries[0])

    def test_story_outline_routes_history_as_optional_context(self):
        history=[{'title':f'Older story {i}','plot':'old summary '*1000,
                  'narration':'full private narration '*10000} for i in range(30)]
        class CapturedRequest(Exception):
            pass
        with patch('workflow.request_text',side_effect=CapturedRequest) as request:
            with self.assertRaises(CapturedRequest):
                w.make_story('2026-11-01',history)
        payload=request.call_args.args[1]
        self.assertEqual(len(payload['optional_context']),30)
        self.assertNotIn('old summary',payload['messages'][0]['content'])
        self.assertNotIn('full private narration',str(payload))
        self.assertIn('Verified factual anchors',payload['messages'][0]['content'])
        self.assertEqual(payload['max_completion_tokens'],5200)

    def test_model_substitution_and_non_text_endpoints_are_refused(self):
        payload = self.payload()
        payload['model'] = 'different/model'
        with patch.object(s, 'load_model') as load:
            with self.assertRaisesRegex(s.StoryGenerationError, 'STORY_MODEL'):
                s.request_story('chat/completions', payload)
            with self.assertRaisesRegex(s.StoryGenerationError, 'script JSON'):
                s.request_story('audio/speech', self.payload())
        load.assert_not_called()

    def test_runtime_failure_does_not_print_or_retry_private_content(self):
        model = self.model(create_chat_completion=Mock(side_effect=RuntimeError('private narration')))
        with patch.object(s, 'load_model', return_value=model):
            with self.assertRaises(s.StoryGenerationError) as caught:
                s.request_story('chat/completions', self.payload())
        self.assertNotIn('private narration', str(caught.exception))
        model.create_chat_completion.assert_called_once()

    def test_model_checksum_detects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'model.gguf'
            path.write_bytes(b'expected weights')
            with patch.object(s, 'GGUF_SHA256', hashlib.sha256(b'expected weights').hexdigest()):
                self.assertTrue(s.verify_model(path))
                path.write_bytes(b'corrupt weights')
                self.assertFalse(s.verify_model(path))

    def test_model_load_is_pinned_anonymous_cpu_and_reused(self):
        llama = Mock(return_value=self.model())
        with patch.object(s, '_model', None), patch('huggingface_hub.hf_hub_download', return_value='/weights.gguf') as download, patch.dict('sys.modules', {'llama_cpp': types.SimpleNamespace(Llama=llama)}), patch.object(s, 'verify_model', return_value=True):
            model = s.load_model()
            self.assertIs(s.load_model(), model)
        download.assert_called_once_with(repo_id=s.GGUF_REPO, filename=s.GGUF_FILE,
            revision=s.GGUF_REVISION, token=False, force_download=False)
        self.assertEqual(llama.call_args.kwargs['n_gpu_layers'], 0)
        self.assertFalse(llama.call_args.kwargs['verbose'])
        llama.assert_called_once()

    def test_bad_download_is_bounded_and_runtime_does_not_load(self):
        llama = Mock()
        with patch.object(s, '_model', None), patch('huggingface_hub.hf_hub_download', return_value='/weights.gguf') as download, patch.dict('sys.modules', {'llama_cpp': types.SimpleNamespace(Llama=llama)}), patch.object(s, 'verify_model', return_value=False), patch.object(s.time, 'sleep'):
            with self.assertRaisesRegex(s.StoryGenerationError, 'three attempts'):
                s.load_model()
        self.assertEqual(download.call_count, 3)
        llama.assert_not_called()
