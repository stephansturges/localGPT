"""Budget native text-summary requests before they reach the local Qwen provider."""
import copy
from functools import wraps
from contextvars import ContextVar
_SUMMARY_CALL=ContextVar("localgpt_native_summary_call",default=False)

def wrap_summary(original):
 @wraps(original)
 async def scoped(*args,**kwargs):
  token=_SUMMARY_CALL.set(True)
  try:return await original(*args,**kwargs)
  finally:_SUMMARY_CALL.reset(token)
 return scoped

def wrap(original):
 @wraps(original)
 async def guarded(request,form_data,user,bypass_filter=False,bypass_system_prompt=False):
  metadata=form_data.get('metadata') or {}
  if _SUMMARY_CALL.get() and metadata.get('task')=='context_compaction' and form_data.get('model') in ('muse-glimmer-1.5-30b-abliterated','qwen4-35b-a3b','localgpt-deep-research'):
   from context_budget_filter import Filter,SUMMARY_RULES
   body=copy.deepcopy(form_data)
   body['messages']=[{'role':'system','content':SUMMARY_RULES},*body.get('messages',[])]
   body=await Filter().request(body,__user__=user.model_dump(),__request__=request,__metadata__=metadata)
   # The summarization instructions were included in the measured prompt.
   # Adding the full chat-agent system prompt afterwards invalidates that count.
   return await original(request,body,user,bypass_filter=bypass_filter,bypass_system_prompt=True)
  return await original(request,form_data,user,bypass_filter=bypass_filter,bypass_system_prompt=bypass_system_prompt)
 return guarded

def install():
 import open_webui.utils.chat as chat
 if getattr(chat.generate_chat_completion,'_localgpt_compaction_budget',False):return
 guarded=wrap(chat.generate_chat_completion);guarded._localgpt_compaction_budget=True
 chat.generate_chat_completion=guarded
 import open_webui.utils.context_compaction as native
 from .reference_ledger import wrap_summary as preserve_references
 native._generate_summary=wrap_summary(preserve_references(native._generate_summary))
 from .compaction_budget import install as install_measured_compaction
 install_measured_compaction()
