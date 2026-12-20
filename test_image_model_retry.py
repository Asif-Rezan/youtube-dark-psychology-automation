import types
import unittest
from unittest.mock import Mock,patch
from image_cpu import model_load_retry


def http_failure(code):
    inner=RuntimeError('HTTP failure');inner.response=types.SimpleNamespace(status_code=code,headers={})
    outer=OSError('Cannot load uncached model');outer.__cause__=inner
    return outer


class ModelDownloadTests(unittest.TestCase):
    def test_wrapped_rate_limit_recovers_with_bounded_backoff(self):
        load=Mock(side_effect=[http_failure(429),http_failure(503),'model'])
        with patch('image_cpu.time.sleep') as sleep,patch('image_cpu.os.getpid',return_value=13):
            self.assertEqual(model_load_retry(load),'model')
        self.assertEqual([c.args[0] for c in sleep.call_args_list],[30,60])

    def test_repeated_rate_limit_stops_after_four_attempts(self):
        load=Mock(side_effect=http_failure(429))
        with patch('image_cpu.time.sleep'),self.assertRaisesRegex(RuntimeError,'four transient retries'):model_load_retry(load)
        self.assertEqual(load.call_count,4)

    def test_auth_not_found_and_memory_errors_are_not_retried(self):
        for error in (http_failure(401),http_failure(403),http_failure(404),MemoryError('memory')):
            load=Mock(side_effect=error)
            with patch('image_cpu.time.sleep') as sleep,self.assertRaises(type(error)):model_load_retry(load)
            self.assertEqual(load.call_count,1);sleep.assert_not_called()

    def test_retry_after_is_honored_but_bounded(self):
        error=http_failure(429);error.__cause__.response.headers={'Retry-After':'99999'}
        with patch('image_cpu.time.sleep') as sleep,patch('image_cpu.os.getpid',return_value=13):
            model_load_retry(Mock(side_effect=[error,'model']))
        sleep.assert_called_once_with(300)
