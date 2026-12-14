import unittest
from pathlib import Path
import yaml
class ImageDependencyTests(unittest.TestCase):
 def test_image_job_avoids_unneeded_speech_release_download(self):
  data=yaml.safe_load(Path('.github/workflows/daily-upload.yml').read_text())
  image_steps=' '.join(step.get('run','') for step in data['jobs']['images']['steps'])
  self.assertIn('requirements-image.txt',image_steps)
  self.assertNotIn('requirements-cpu.txt',image_steps)
  image=Path('requirements-image.txt').read_text()
  for speech in ['spacy','en_core_web','kokoro','faster-whisper']:self.assertNotIn(speech,image)
  prepare=' '.join(step.get('run','') for step in data['jobs']['prepare']['steps'])
  self.assertIn('requirements-cpu.txt',prepare)
