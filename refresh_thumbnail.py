"""Replace one saved video's thumbnail using the current renderer."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from thumbnail_design import generate_thumbnail


def refresh(store, client, source_run, channel, output):
    if not re.fullmatch(r'daily-[0-9]+', source_run):
        raise ValueError('Expected the original daily-<GitHub run ID>')
    key=f'runs/{source_run}/state.json'
    state=store.load(key,{})
    video_id=state.get('video_id')
    story=state.get('story',{})
    if not video_id or not all(story.get(field) for field in ('title','thumbnail_prompt','thumbnail_text')):
        raise ValueError('Saved video identity and thumbnail story are required')
    items=client.videos().list(part='snippet',id=video_id).execute(num_retries=3).get('items',[])
    if (len(items)!=1 or items[0]['id']!=video_id
            or items[0]['snippet'].get('channelId')!=channel
            or items[0]['snippet'].get('title')!=story['title']):
        raise ValueError('Saved video differs from the expected channel or title')
    output.mkdir(parents=True,exist_ok=True)
    target=generate_thumbnail(story,output,source_run)
    from googleapiclient.http import MediaFileUpload
    response=client.thumbnails().set(videoId=video_id,media_body=MediaFileUpload(
        str(target),mimetype='image/jpeg')).execute(num_retries=3)
    if not response.get('items'):
        raise RuntimeError('Thumbnail update was not confirmed')
    receipt=dict(video_id=video_id,title=story['title'],
                 sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                 design=json.loads((output/'thumbnail-design.json').read_text()))
    state['thumbnail_refresh']=receipt
    store.save(key,state)
    (output/'refresh-receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(dict(video_id=video_id,title=story['title'],thumbnail_updated=True)),flush=True)
    return receipt


if __name__=='__main__':
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from workflow import Store,required
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run',required=True)
    args=parser.parse_args()
    client=build('youtube','v3',credentials=Credentials.from_authorized_user_info(
        json.loads(required('YOUTUBE_TOKEN_JSON'))),cache_discovery=False)
    refresh(Store(),client,args.source_run,required('EXPECTED_CHANNEL_ID'),Path('output/thumbnail-refresh'))
