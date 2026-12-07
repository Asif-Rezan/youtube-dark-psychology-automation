"""Restrained crimson/ivory grade and phone-readable branded subtitles."""
import html,re
from pathlib import Path

GRADE='colorbalance=rs=0.065:gs=-0.015:bs=-0.025:rm=0.025:gm=-0.005:bm=-0.01:rh=0.015:gh=0.01:bh=0:pl=1,eq=contrast=1.04:saturation=0.94:gamma=1.02'

def ass_time(value):
 h,m,s,ms=map(int,re.split('[:,]',value))
 return f'{h}:{m:02}:{s:02}.{ms//10:02}'

def branded_captions(source,target):
 # The original SRT remains available for YouTube CC; only the burn-in is styled.
 text=Path(source).read_text(encoding='utf-8-sig').replace('\r\n','\n')
 cues=re.findall(r'(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})[^\n]*\n(.*?)(?=\n\s*\n|\Z)',text,re.S)
 if not cues:raise ValueError('No timed subtitle cues found')
 header='''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Brand,Oswald,64,&H00FFFFFF,&H0000FFFF,&H00080000,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,130,130,85,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
 rows=[]
 for start,end,body in cues:
  body=html.unescape(re.sub(r'<[^>]*>','',body))
  body=body.replace('\\','').replace('{','').replace('}','')
  words=body.upper().split()
  if not words:continue
  styled=[]
  for i,word in enumerate(words):
   colour='&H0000FFFF&' if i in (0,len(words)-1) else '&H00FFFFFF&'
   styled.append('{\\c'+colour+'}'+word)
  rows.append(f'Dialogue: 0,{ass_time(start)},{ass_time(end)},Brand,,0,0,0,,'+ ' '.join(styled))
 if not rows:raise ValueError('Subtitle cues contain no visible words')
 Path(target).write_text(header+'\n'.join(rows)+'\n')
 return len(rows)

def video_filter(captions):
 # Apply colour to the scenery BEFORE text, so white/yellow glyphs stay exact.
 path=str(Path(captions)).replace('\\','/').replace(':',r'\:').replace("'",r"\'")
 fonts=str(Path(__file__).resolve().parent/'assets/brand').replace(':',r'\:').replace("'",r"\'")
 return GRADE+f",ass=filename='{path}':fontsdir='{fonts}'"
