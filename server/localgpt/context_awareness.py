"""Measured context state for the model and native chat status events."""
import json,time
from functools import wraps
from serving_limits import context_for, checkpoint_for
CONTEXT=context_for()
COMPACT_AT=checkpoint_for()
MARKER='[LOCAL CONTEXT BUDGET]'

def native(body,request):
 metadata=body.get('metadata') or getattr(getattr(request,'state',None),'metadata',{}) or {}
 return metadata if metadata.get('chat_id') and metadata.get('message_id') and not metadata.get('task') else None

def remember(request,body,count,output):
 if request is None or not native(body,request):return
 context=context_for(body.get('model','qwen4-35b-a3b')); compact=checkpoint_for(body.get('model','qwen4-35b-a3b'))
 request.state._localgpt_context_status={'input_tokens':count,'context_window':context,'output_reserved':output,
  'remaining_input_headroom':max(0,context-512-output-count),'percent_used':round(100*count/context,1),
  'compaction_trigger':compact,'pressure':'high' if count>=compact else 'approaching' if count>=int(context*.65) else 'normal',
  'measured_at':time.time(),'notice':'This measures the last prepared prompt, including system instructions and tool schemas. Tool results arriving afterwards will be counted before the next model call.'}

def prepare(request,body):
 status=getattr(request.state,'_localgpt_context_status',None)
 if not status or not native(body,request) or status['pressure']=='normal':return body
 text=(MARKER+'\n'+json.dumps(status)+'\nKeep working on the user’s actual goal. Context is becoming full: prefer focused source passages and concise tool output. Preserve decisions, exact source URLs, artifact identifiers, pending child jobs and next actions in a concise progress checkpoint. The server compacts old turns automatically; do not pretend you can increase the context window or have saved a checkpoint without tool confirmation. Do not start a large new branch before finishing or checkpointing the current step.')
 # Provider-owned copy only; never rewrite persisted user messages.
 body['messages']=[m for m in body.get('messages',[]) if not (m.get('role')=='system' and isinstance(m.get('content'),str) and m['content'].startswith(MARKER))]
 body['messages'].insert(0,{'role':'system','content':text})
 return body

async def notify(request,body):
 metadata=native(body,request);status=getattr(request.state,'_localgpt_context_status',None)
 if not metadata or not status:return
 previous=getattr(request.state,'_localgpt_context_notified',None)
 if previous is not None and abs(previous-status['input_tokens'])<2000:return
 try:
  from open_webui.socket.main import get_event_emitter
  emitter=await get_event_emitter(metadata)
  if emitter:
   await emitter({'type':'status','data':{'action':'context_budget','response_mode':status.get('response_mode'),'reasoning_effort':status.get('reasoning_effort'),'thinking_limit':status.get('thinking_limit'),'description':f"Context: {status['input_tokens']:,} / {status['context_window']:,} tokens ({status['percent_used']}%). Automatic checkpoint near {status['compaction_trigger']:,}.",'done':True,'hidden':False}})
  request.state._localgpt_context_notified=status['input_tokens']
 except Exception:
  # A disconnected status socket must not interrupt model generation.
  pass

def install():
 import open_webui.utils.tools as tools
 import open_webui.utils.middleware as middleware
 from .hooks import tool
 original=tools.get_builtin_tools
 @wraps(original)
 async def scoped(request,extra_params,features=None,model=None,is_note_chat=False):
  result=await original(request,extra_params,features,model,is_note_chat=is_note_chat)
  if (model or {}).get('id') in ('muse-glimmer-1.5-30b-abliterated','qwen4-35b-a3b','localgpt-deep-research'):
   async def context_status():return json.dumps(getattr(request.state,'_localgpt_context_status',{'notice':'No prompt measurement has completed yet.'}))
   result['context_status']=tool('context_status','Read the measured token budget for the latest prepared prompt, reserved answer space and automatic compaction threshold. Use focused tool results when headroom is low; old turns are checkpointed by the server.',{},[],context_status)
  return result
 tools.get_builtin_tools=scoped;middleware.get_builtin_tools=scoped
