import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch
from refresh_thumbnail import refresh


class RefreshThumbnailTests(unittest.TestCase):
    def fixtures(self):
        story=dict(title='Dark Psychology: Motives',thumbnail_prompt='An adult face beside a closed envelope',
                   thumbnail_text='WHO HIDES MOTIVES?')
        state=dict(video_id='video',story=story,phase='verified_public')
        store,client=Mock(),Mock()
        store.load.return_value=state
        client.videos().list().execute.return_value={'items':[
            dict(id='video',snippet=dict(channelId='channel',title=story['title']))]}
        client.thumbnails().set().execute.return_value={'items':[{'default':{'url':'accepted'}}]}
        return store,client,state

    def test_wrong_channel_stops_before_generation_or_update(self):
        store,client,state=self.fixtures()
        with tempfile.TemporaryDirectory() as tmp,patch('refresh_thumbnail.generate_thumbnail') as generate:
            with self.assertRaisesRegex(ValueError,'expected channel'):
                refresh(store,client,'daily-123','other',Path(tmp))
        generate.assert_not_called()
        client.thumbnails().set.reset_mock()
        store.save.assert_not_called()

    def test_refresh_updates_only_the_saved_thumbnail_and_records_the_design(self):
        store,client,state=self.fixtures()
        def generate(story,out,identity):
            (out/'thumbnail-design.json').write_text(json.dumps({'version':'red-character-headroom-v10'}))
            target=out/'thumbnail.jpg';target.write_bytes(b'image');return target
        client.videos().insert.reset_mock()
        with tempfile.TemporaryDirectory() as tmp,patch('refresh_thumbnail.generate_thumbnail',side_effect=generate):
            receipt=refresh(store,client,'daily-123','channel',Path(tmp))
        self.assertEqual(receipt['video_id'],'video')
        self.assertEqual(state['phase'],'verified_public')
        self.assertEqual(client.thumbnails().set.call_args.kwargs['videoId'],'video')
        client.videos().insert.assert_not_called()
        client.videos().update.assert_not_called()
        store.save.assert_called_once_with('runs/daily-123/state.json',state)
