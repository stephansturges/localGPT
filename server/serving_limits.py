"""Shared limits for the single-model gateway and native chat extensions."""
import os

DEFAULT_MODEL = 'muse-glimmer-1.5-30b-abliterated'
CONTEXT = int(os.environ.get('LOCALGPT_CONTEXT', '131072'))
if not 4096 <= CONTEXT <= 1048576:
    raise ValueError('Set LOCALGPT_CONTEXT to the context length of your model server.')


def context_for(model=DEFAULT_MODEL):
    return CONTEXT


def checkpoint_for(model=DEFAULT_MODEL):
    return context_for(model) * 3 // 4
