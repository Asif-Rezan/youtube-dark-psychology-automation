import tempfile,unittest
from pathlib import Path
from video_branding import branded_captions,video_filter
class BrandingTests(unittest.TestCase):
 def test_timing_and_speech_retained_without_ass_injection(self):
  with tempfile.TemporaryDirectory() as t:
   s=Path(t)/'captions.srt';a=Path(t)/'captions.ass'
   s.write_text('1\n00:01:02,340 --> 00:01:04,560\nStay calm and think.\n\n2\n00:01:04,560 --> 00:01:05,900\n{\\pos(0,0)}Safe words\n')
   self.assertEqual(branded_captions(s,a),2)
   result=a.read_text();self.assertIn('0:01:02.34,0:01:04.56',result)
   self.assertIn('STAY',result);self.assertIn('THINK.',result);self.assertNotIn('\\pos',result)
   self.assertLess(video_filter(a).index('colorbalance'),video_filter(a).index('ass='))
 def test_empty_captions_stop_before_render(self):
  with tempfile.TemporaryDirectory() as t:
   s=Path(t)/'c.srt';s.write_text('')
   with self.assertRaises(ValueError):branded_captions(s,Path(t)/'c.ass')
