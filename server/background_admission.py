"""Exclusive local background research lease."""
import contextlib,fcntl,os,stat
from pathlib import Path
from runtime_paths import STATE
ROOT=STATE/'worker'
class Busy(Exception):pass

@contextlib.contextmanager
def lease(root=ROOT):
 root=Path(root)
 fd=os.open(root/'background.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 try:
  info=os.fstat(fd)
  if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o600:raise Busy('Unsafe admission lock')
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise Busy('Another background execution is active') from None
  yield fd
 finally:os.close(fd)
