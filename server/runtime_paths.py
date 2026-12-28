"""Per-installation state lives outside the source checkout."""
import os
from pathlib import Path
import secrets
import stat

CHECKOUT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("LOCALGPT_HOME", Path.home()/".local"/"share"/"localgpt")).expanduser().resolve()
if STATE.is_relative_to(CHECKOUT):
    raise RuntimeError("Choose LOCALGPT_HOME outside the source checkout.")


def key_path(service):
    if service not in {'browser','voice','gateway','worker','webui','images'}:
        raise ValueError('Unknown service')
    return STATE / service / ('worker_key.txt' if service=='worker' else 'api_key.txt')


def read_key(service):
    path = key_path(service)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(f"Check ownership and permissions on {service} key.")
    value = path.read_text().strip()
    if len(value)<32 or not value.isascii() or not value.isprintable():
        raise ValueError(f"Invalid {service} key.")
    return value


def initialize():
    for directory in [STATE, *(STATE/x for x in ('browser','voice','gateway','worker','webui','images','research')),
                      STATE/'browser/data',STATE/'worker/data',STATE/'voice/data',STATE/'voice/setup']:
        directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode & 0o077:
            raise PermissionError("Use a private state directory owned by the current user.")
    for service in ('browser','voice','gateway','worker','webui','images'):
        path = key_path(service)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            read_key(service)
        else:
            with os.fdopen(fd, 'w') as stream:
                stream.write(secrets.token_urlsafe(48)+'\n')


if __name__ == '__main__':
    os.umask(0o077)
    initialize()
    print("Private localGPT state initialized. Existing keys preserved.")
