"""Package a local TinyASR checkout. No network access or Git metadata needed."""
from hashlib import sha256
from pathlib import Path
import io
import json
import sys
import zipfile

REVISION = '39021c5372df3d311c9968583c60331e03ab097b'
SOURCE_INDEX_SHA256 = '0ff1ccccadc0e84b4ced8c52b0c2ea2dca46a8495be9966274108cf45821e587'
FILES = {
    'wasm': ('web/tinyasr.wasm', 'feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7'),
    'vad': ('models/silero_vad.onnx.gz', '4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13'),
    'en': ('models/en-ru-uk.tzf.gz', '5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53'),
    'fr': ('models/fr-de.tzf.gz', 'bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226'),
}


def source_archive(root):
    paths = [root / name for name in ('LICENSE', 'README.md', 'Cargo.toml', 'web/build.sh')]
    for folder in ('src', 'include', 'web/wasm'):
        paths.extend(p for p in (root / folder).rglob('*') if p.is_file())
    sources = {p.relative_to(root).as_posix(): p.read_bytes() for p in paths}
    index = {name: sha256(data).hexdigest() for name, data in sources.items()}
    if sha256(json.dumps(index, sort_keys=True).encode()).hexdigest() != SOURCE_INDEX_SHA256:
        raise ValueError(f'Use a clean TinyASR source tree at {REVISION}')
    # Only the verified upstream files are placed in the public archive.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in sorted(sources.items()):
            archive.writestr(zipfile.ZipInfo('tinyasr/' + name), data, zipfile.ZIP_DEFLATED)
    return buffer.getvalue(), sources['LICENSE'].decode()


def package(root):
    destination = Path('dist')
    manifest = {}

    def emit(key, suffix, data, expected=None):
        digest = sha256(data).hexdigest()
        if expected is not None and digest != expected:
            raise ValueError(f'Unexpected bytes in TinyASR {key}')
        name = f'lg-asr-{digest[:16]}.{suffix}'
        (destination / name).write_bytes(data)
        manifest[key] = dict(name=name, hash=digest, bytes=len(data))

    archive, license_text = source_archive(root)
    for key, (name, expected) in FILES.items():
        emit(key, 'wasm' if key == 'wasm' else 'bin', (root / name).read_bytes(), expected)
    emit('source', 'zip', archive)
    notice = (
        f'TinyASR · https://github.com/dkaraush/tinyasr/tree/{REVISION}\n'
        'Unmodified WebAssembly binary and compressed language model packs.\n'
        f'Corresponding source and build scripts · ./{manifest["source"]["name"]}\n'
        f'English · ./{manifest["en"]["name"]}\n'
        f'French · ./{manifest["fr"]["name"]}\n\n'
        'Silero VAD · https://github.com/snakers4/silero-vad\n'
        + Path('SILERO-LICENSE.txt').read_text() + '\nTinyASR\n' + license_text
    )
    emit('notice', 'txt', notice.encode())
    print(json.dumps(manifest))


if __name__ == '__main__':
    package(Path(sys.argv[1]))
