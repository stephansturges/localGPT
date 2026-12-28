"""Accept uploaded inline images only; never fetch media from caller-supplied URLs."""
import base64
import binascii

MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_IMAGES = 4
PREFIXES = ('data:image/png;base64,', 'data:image/jpeg;base64,',
            'data:image/webp;base64,', 'data:image/gif;base64,')

def validate_media(payload):
    images = 0
    def walk(value):
        nonlocal images
        if isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            kind = value.get('type')
            if kind in ('image_url', 'input_image'):
                image = value.get('image_url')
                url = image.get('url') if isinstance(image, dict) else image
                if not isinstance(url, str) or not url.startswith(PREFIXES):
                    raise ValueError('Upload an image or send a base64 PNG/JPEG/WebP/GIF data URL. Remote and local-file media URLs are disabled.')
                data = url.split(',', 1)[1]
                if len(data) > (MAX_IMAGE_BYTES + 2) // 3 * 4:
                    raise ValueError('Each encoded image is limited to 4 MiB. Resize the image before sending it.')
                try:
                    decoded = base64.b64decode(data, validate=True)
                except (ValueError, binascii.Error):
                    raise ValueError('Invalid base64 image data.') from None
                if not decoded or len(decoded) > MAX_IMAGE_BYTES:
                    raise ValueError('Each image must be nonempty and at most 4 MiB.')
                images += 1
                if images > MAX_IMAGES:
                    raise ValueError('Send at most four images in one model request. Start a new chat or remove earlier image attachments.')
            elif kind in ('video_url', 'input_video', 'input_audio', 'audio_url', 'input_file'):
                raise ValueError('Use the WebUI document and speech upload routes. Direct video/audio/file inputs are disabled on the model API.')
            else:
                for item in value.values():
                    walk(item)
    for name in ('messages', 'input'):
        if name in payload:
            walk(payload[name])
    # Keep caller overrides from enlarging the profiled encoder workload.
    payload.pop('mm_processor_kwargs', None)
