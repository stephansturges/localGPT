"""Browser-local Glimmer controls for interactive WebUI chat only."""
from collections import Counter
import re
import threading
MODEL = 'muse-glimmer-1.5-30b-abliterated'
COOKIE = '__Host-localgpt-effort'
CHOICES = {'quick': 'low', 'balanced': 'medium', 'deep': 'high'}
_LOCK = threading.Lock()
_COUNTS = Counter()

# The model encodes effort before the conversation. Changing it on a long
# thread can cost more in repeated prompt processing than it saves in decode.
SHORT_HISTORY = 3200
SHORT_THINKING = 96
_SIMPLE = re.compile(
    r"^(?:(?:please|hey|bonjour|s'il te plaît|s'il vous plaît)[, ]+)?"
    r"(?:(?:in (?:one|a) (?:short )?sentence|en une phrase)[, ]+)?"
    r"(?:hi|hello|hey|good (?:morning|evening)|thanks?|thank you|"
    r"what (?:is|are|does)|what's|who (?:is|was)|where (?:is|are)|when (?:did|was)|"
    r"why (?:does|do|is|are)|how (?:do|does|did|is|are)|"
    r"tell me (?:about|in|how|why)|give me a (?:brief|short)|define|explain|"
    r"translate|rewrite|rephrase|proofread|summari[sz]e|"
    r"bonjour|salut|merci|quel(?:le)?s? (?:est|sont)|qui est|où (?:est|sont)|"
    r"comment|pourquoi|c'est quoi|qu'est[- ]ce|explique|définis|traduis|résume|reformule)\b")
_COMPLEX = re.compile(
    r"[\d=+*/<>×÷@#\x60{}\[\]|\\]|https?:|www\.|\b(?:"
    r"search|browse|research|investigate|analy[sz]\w*|compar\w*|contrast|"
    r"verify|fact.check|check|look up|cite|citations?|sources?|references?|"
    r"current\w*|recent\w*|latest|news|today|tonight|tomorrow|now|live|price\w*|"
    r"weather|forecast|schedule|release\w*|version\w*|update\w*|president|election\w*|"
    r"prove|proof|derive|solv\w*|reason\w*|think|steps?|detail(?:s|ed)?|depth|"
    r"calcul\w*|comput\w*|math\w*|equation\w*|how (?:much|many)|square root|"
    r"code|debug\w*|build|implement\w*|design|plan\w*|evaluate|optimi[sz]\w*|"
    r"python|script|query|sql|api|error\w*|command\w*|diagnos\w*|tools?|"
    r"files?|documents?|image\w*|attached|above|previous\w*|earlier|again|"
    r"should|best|recommend\w*|safe\w*|risk\w*|medic\w*|health\w*|treat\w*|"
    r"pain|symptoms?|drug\w*|dose\w*|dosage|pregnan\w*|emergency|legal\w*|"
    r"law\w*|tax\w*|financ\w*|invest\w*|bank\w*|secur\w*|password\w*|"
    r"then|also|as well as|and (?:how|why|what|when|where|explain)|"
    r"multi.stage|complex|theorem|algorithm\w*|puzzle|logic\w*|quantum|relativity|"
    r"recherch\w*|cherch\w*|actuel\w*|actualité\w*|aujourd'hui|demain|récent\w*|"
    r"dernier\w*|prix|météo|détails?|preuve|vérifi\w*|combien|médic\w*|"
    r"risque\w*|urgence|santé|sécurité|droit|et ensuite|puis)\b")


def routine_turn(body, meta):
    """Only accelerate short, standalone, plain-text browser requests."""
    features = meta.get('features') or {}
    user = meta.get('user_message')
    params = meta.get('params') or {}
    if (not isinstance(user, dict) or user.get('role') != 'user'
            or not isinstance(features, dict) or features.get('voice')
            # Image generation and web access are enabled by default even
            # for plain text. Reject actual attachments and tool activity.
            or features.get('code_interpreter')
            or not isinstance(params, dict) or params.get('model_controls')
            or meta.get('automation_id') or meta.get('tool_approval_resume')
            or meta.get('files') or user.get('files') or body.get('files')
            or body.get('chat_template_kwargs') or body.get('chat_template')
            or body.get('response_format') or body.get('tool_choice') not in (None, 'auto')):
        return False
    text = user.get('content')
    if not isinstance(text, str) or not 1 <= len(text) <= 240:
        return False
    messages = body.get('messages')
    if not isinstance(messages, list) or not messages or len(messages) > 10:
        return False
    size = 0
    for msg in messages:
        if not isinstance(msg, dict) or msg.get('role') not in ('user', 'assistant', 'system'):
            return False
        content = msg.get('content')
        if not isinstance(content, str) or msg.get('tool_calls') or msg.get('files'):
            return False
        if msg['role'] != 'system':
            size += len(content) + len(str(msg.get('reasoning_content') or msg.get('reasoning') or ''))
            if size > SHORT_HISTORY:
                return False
    # Expanded skills, file context and regenerated instructions can change
    # the task. The held user message alone is insufficient on a continuation.
    if messages[-1]['role'] != 'user' or messages[-1]['content'].strip() != text.strip():
        return False
    text = ' '.join(text.lower().replace('’', "'").split())
    return (len(text.split()) <= 36 and text.count('?') <= 1 and ';' not in text
            and bool(_SIMPLE.match(text)) and not _COMPLEX.search(text))


def apply(request, body):
    """Update only the provider-owned copy before final context measurement."""
    meta = body.get('metadata') or {}
    if (body.get('model') != MODEL or not meta.get('chat_id') or not meta.get('message_id')
            or not meta.get('session_id') or meta.get('task') or getattr(request.state, 'internal', False)
            or getattr(getattr(request, 'url', None), 'path', None) not in
                ('/api/chat/completions', '/api/v1/chat/completions')):
        return None
    if body.get('stream'):
        # Keep engine-reported counts available even on long streamed replies.
        options = body.get('stream_options')
        if options is None:
            options = body['stream_options'] = {}
        if isinstance(options, dict):
            options.setdefault('include_usage', True)
    mode = request.cookies.get(COOKIE, 'balanced')
    if mode not in CHOICES:
        mode = 'balanced'
    template = body.get('chat_template_kwargs') or {}
    if (body.get('reasoning_effort') is not None or body.get('reasoning_budget') is not None
            or body.get('thinking_token_budget') is not None or not isinstance(template, dict)
            or template.get('enable_thinking') is False or 'reasoning_effort' in template):
        return 'custom'
    if mode != 'balanced':
        body['reasoning_effort'] = CHOICES[mode]
    if mode == 'quick':
        # The normal context fitter can lower this further on a short output.
        body['thinking_token_budget'] = 256
    elif mode == 'balanced' and routine_turn(body, meta):
        body['reasoning_effort'] = 'low'
        body['thinking_token_budget'] = SHORT_THINKING
    return mode


def record(mode):
    if mode in CHOICES or mode == 'custom':
        with _LOCK:
            _COUNTS[mode] += 1


def counts():
    with _LOCK:
        return {key: _COUNTS[key] for key in (*CHOICES, 'custom')}
