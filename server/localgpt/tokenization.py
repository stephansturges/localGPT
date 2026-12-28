"""Match the local chat API's reasoning aliases when measuring its prompt.

The installed vLLM chat endpoint maps reasoning_content to reasoning before
rendering. Its tokenize endpoint omits that normalization and otherwise drops
the legacy field. Count the same conversation without changing the sent request.
"""
import copy


def normalized_messages(messages):
    result = copy.deepcopy(messages)
    for message in result:
        if not isinstance(message, dict):
            continue  # Leave invalid input for the server's ordinary validation.
        legacy = message.pop('reasoning_content', None)
        if legacy is not None and message.get('reasoning') is None:
            message['reasoning'] = legacy
    return result
