"""Download public model weights and generate images on a cloud CPU runner.

This does not call Hugging Face Inference Providers and consumes no inference
API credits. The default model revision is pinned for reproducibility.
"""
import argparse
import os
from pathlib import Path
import time
import re


class ImageSafetyBlocked(RuntimeError):
    """The model's safety checker rejected a generated image."""


def safer_prompt(prompt):
    """Keep the scene's setting and props while removing graphic/sexual details."""
    replacements = [
        (r'\b(?:bloodied|bloody|gory|gore|bleeding|bloodstains?)\b', 'dramatic'),
        (r'\b(?:corpse|dead body|mutilated body)\b', 'unoccupied place'),
        (r'\b(?:nude|naked|undressed|lingerie|underwear)\b', 'fully clothed'),
        (r'\b(?:strangling|stabbing|shooting|beating|torturing|assaulting)\b', 'confronting'),
        (r'\b(?:knife|gun|pistol|weapon)\b', 'personal belongings'),
        (r'\b(?:sexual assault|rape|abuse)\b', 'tense disagreement'),
        (r'\b(?:wound|injury|bruises?)\b', 'signs of distress'),
    ]
    for pattern, replacement in replacements:
        prompt = re.sub(pattern, replacement, prompt, flags=re.I)
    # Preserve the scene's visual anchor before the encoders' token limit.
    return (prompt + ' Safe non-graphic historical reconstruction; fully clothed people, '
            'no violence or exposed bodies.')

def recovery_prompt(prompt):
    """Reframe the same setting and props as an unoccupied evidence scene."""
    scene = re.sub(r'\b(?:people|person|man|woman|men|women|crowd|workers|soldiers|ruler|child|children)\b',
                   'historical setting', prompt, flags=re.I)
    return safer_prompt('Unoccupied historical site and artifacts, environmental documentary view. '
                        + scene + ' Focus on architecture, tools and landscape; no people depicted.')


# Previous image model, retained for easy restoration:
# MODEL = 'Lykon/dreamshaper-8'
# REVISION = 'a7e52b98680b1ba8ff7bce97c7f9f2e2e5337917'
MODEL = 'segmind/SSD-1B'
REVISION = '60987f37e94cd59c36b1cba832b9f97b57395a10'
_pipeline = None

def model_load_retry(load):
    """Retry only transient Hub/network failures, including wrapped metadata errors."""
    for attempt in range(4):
        try:return load()
        except Exception as error:
            current=error;seen=set();transient=False;status=None;retry_after=0
            while current is not None and id(current) not in seen:
                seen.add(id(current));response=getattr(current,'response',None)
                code=getattr(response,'status_code',None)
                if code in (408,429,500,502,503,504):
                    transient=True;status=code
                    try:retry_after=float(response.headers.get('Retry-After',0))
                    except (AttributeError,TypeError,ValueError):pass
                if isinstance(current,(TimeoutError,ConnectionError)) or type(current).__name__ in (
                    'ReadTimeout','ConnectTimeout','ConnectionError','ConnectError','ReadError','RemoteProtocolError'):
                    transient=True
                current=current.__cause__ or current.__context__
            if not transient:raise
            if attempt==3:raise RuntimeError('Public image-model download failed after four transient retries; saved media checkpoints are preserved') from error
            delay=min(300,max(30*2**attempt,retry_after))+(os.getpid()%13)
            print({'stage':'image_model_download_retry','attempt':attempt+1,'status':status,'delay_seconds':delay},flush=True)
            time.sleep(delay)

def generate(prompt, path, *, allow_text=False, seed=None, style=None, width=None, height=None, preserve_subject=False):
    global _pipeline
    if style not in (None, 'storybook-3d', 'dark-graphic'):
        raise ValueError('Unsupported image style')
    import torch
    from diffusers import DiffusionPipeline, DPMSolverMultistepScheduler
    torch.set_num_threads(min(os.cpu_count() or 2, 4))
    model = os.getenv('CPU_IMAGE_MODEL') or MODEL
    revision = os.getenv('CPU_MODEL_REVISION') or (REVISION if model == MODEL else 'main')
    if _pipeline is None:
        print('Loading public image-model weights on CPU', flush=True)
        # Pinned public SSD-1B safetensors on CPU. Keep the model's safety checker.
        _pipeline = model_load_retry(lambda: DiffusionPipeline.from_pretrained(model, revision=revision,
            torch_dtype=torch.float32, use_safetensors=True, trust_remote_code=False))
        _pipeline.scheduler = DPMSolverMultistepScheduler.from_config(
            _pipeline.scheduler.config, algorithm_type='dpmsolver++', use_karras_sigmas=True)
        _pipeline.to('cpu')
        _pipeline.enable_attention_slicing()
        _pipeline.enable_vae_slicing()
    width = int(os.getenv('CPU_IMAGE_WIDTH', '1024')) if width is None else int(width)
    height = int(os.getenv('CPU_IMAGE_HEIGHT', '576')) if height is None else int(height)
    steps = int(os.getenv('CPU_IMAGE_STEPS', '16'))
    if width % 8 or height % 8 or not 256 <= width <= 1536 or not 256 <= height <= 1536:
        raise ValueError('CPU image dimensions must be multiples of eight in 256–1536')
    if not 1 <= steps <= 50:
        raise ValueError('CPU generation requires 1–50 steps')
    pipeline = _pipeline
    start = time.monotonic()
    seed = int(os.getenv('IMAGE_SEED', '42')) if seed is None else seed
    image = None
    initial_prompt = safer_prompt(prompt)
    rewritten = safer_prompt(prompt) if preserve_subject else recovery_prompt(prompt)
    for attempt in range(10):
        # Five seeds per composition; keep input sanitization and output checks.
        candidate = initial_prompt if attempt < 5 else rewritten
        if attempt == 5:
            print('Five safety rejections; retrying the same safe subject with new seeds.' if preserve_subject
                  else 'Five safety rejections; switching to an environmental reconstruction.', flush=True)
        negative = ('blurry, low detail, poor quality, '
            'extra arms, extra legs, deformed hands, duplicate person, watermark, logo, ')
        if style != 'dark-graphic':
            negative += 'anime, cartoon, watercolor, flat colors, line art, cel shading, '
        if style == 'dark-graphic':
            negative += 'photograph, photorealistic, realistic human portrait, oil painting, parchment, folded paper, picture frame, white border, inset panel, beige background, sepia, 3D render, pastel, childish, crowded, tiny subject, busy background, low contrast, underexposed, muddy colors, smiley ball, toy mascot, decorative clutter, multiple competing objects, cropped fingers, extra fingers, full body distant figure, tiny face, expressionless face, decorative scenery, intricate wallpaper, '
        if style == 'storybook-3d':
            negative += 'muppet, felt puppet, toy, childish, crowd, busy background, tiny subject, clutter, '
        if style != 'storybook-3d':
            negative += '3D render, CGI, '
        negative += ('misspelled words, illegible typography, tiny lettering, muddy colors, underexposed, '
                     if allow_text else 'text, letters, ')
        result = pipeline(prompt=candidate, negative_prompt=negative + os.getenv('IMAGE_NEGATIVE_PROMPT', ''), width=width, height=height,
            num_inference_steps=steps, guidance_scale=9.0,
            generator=torch.Generator(device='cpu').manual_seed(seed + attempt * 10007))
        if any(getattr(result, 'nsfw_content_detected', None) or []):
            print(f'Image safety check rejected attempt {attempt+1}/10.', flush=True)
            continue
        image = result.images[0]
        break
    if image is None:
        raise ImageSafetyBlocked('Image blocked after five initial and five rewritten-prompt attempts; preserve run for review')
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    print(f'CPU image generated: {image.width}x{image.height}; {time.monotonic()-start:.1f}s', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prompt', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    generate(args.prompt, args.output)
