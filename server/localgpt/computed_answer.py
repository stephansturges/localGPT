"""Offline publication boundary for answers rendered by a computation.

This prevents a later language-model pass from changing computed output. A
successful execution is not a semantic endorsement of the program or its prose.
"""
import json


def from_execution(result):
    if not isinstance(result, dict) or result.get('status') != 'completed' or result.get('exit_code') != 0:
        raise ValueError('Answer program did not exit successfully')
    if result.get('output_truncated') is not False:
        raise ValueError('Answer program output is truncated or its completeness is unknown')
    try:
        value = json.loads(result['stdout'])
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError('Answer program must print exactly one JSON object') from exc
    if not isinstance(value, dict) or set(value) != {'answer'} or not isinstance(value['answer'], str) or not value['answer'].strip():
        raise ValueError('Answer program must print only a nonempty Markdown answer field')
    return value['answer']
