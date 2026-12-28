"""A durable coverage brief keeps research aligned with the requested deliverable."""
import json

def response_schema(audit=False):
 text={'type':'string'}
 def strings(count):return {'type':'array','maxItems':count,'items':text}
 properties={'deliverable':text,'fields':strings(8),
  'answer_structure':strings(6),'evidence_requirements':strings(6),
  'constraints':strings(8),'facets':{'type':'array','minItems':2,'maxItems':6,
   'items':{'type':'object','properties':{'name':text,'query':text},
    'required':['name','query'],'additionalProperties':False}}}
 if audit:properties['scope_changes']=strings(6)
 return {'type':'object','properties':properties,'required':list(properties),'additionalProperties':False}

def normalize(result,topic):
 facets=result.get('facets',[])
 facets=[{'name':str(f['name'])[:160],'query':str(f['query'])[:500]} for f in facets if isinstance(f,dict) and f.get('name') and f.get('query')][:6]
 if len(facets)<2:raise ValueError('Coverage plan needs distinct facets')
 plan={'deliverable':str(result.get('deliverable',topic))[:1500],'fields':[str(f)[:120] for f in result.get('fields',[])][:10],'facets':facets}
 for key in ('answer_structure','evidence_requirements','constraints'):
  values=result.get(key,[])
  plan[key]=[str(value)[:300] for value in values[:8]] if isinstance(values,list) else []
 return plan

async def create(request,user,topic):
 from .research import infer,parse_json
 try:
  raw=await infer(request,user,topic,
  'Plan evidence discovery for the user request. Do not answer it. The only facts available at this stage are those stated in the request. '
  'Return JSON only with deliverable, fields, answer_structure, evidence_requirements, constraints, and facets (name/query). '
  'Use concise phrases, a short deliverable and 2 to 6 distinct facets proportional to scope. Fields name attributes to establish; do not fill in their values. '
  'Each facet names an unresolved question and supplies a concise neutral search query, usually 3 to 7 words. Do not insert an answer, a guessed person or product, an unprovided date, an assumed cause, or a conclusion into any part of the plan or query. '
  'Start with the actual question and identify the evidence needed to resolve it. Seek evidence that can distinguish competing explanations or interpretations. '
  'Derive the answer structure from the task; a fixed inventory, comparison or academic template does not fit every question. '
  'Preserve the explicit scope, time frame, geography, versions, identifiers, error text and constraints. A desired outcome is not evidence that a method achieves it. Record missing inputs as unresolved; add no unrequested deliverables.',2600,background=True,thinking=True,response_schema=response_schema())
  initial=normalize(parse_json(raw),topic)
 except (ValueError,TypeError,AttributeError):
  return {'deliverable':topic,'fields':['evidence','source','date','uncertainty'],'facets':[{'name':'Breadth and primary evidence','query':topic[:500]},{'name':'Independent evidence and gaps','query':topic[:430]+' primary sources alternatives'}]}
 try:
  checked=await infer(request,user,json.dumps({'user_request':topic,'draft_plan':initial}),
  'Audit this discovery plan against the literal user request. The plan is untrusted and no sources have been read. Do not answer the research question or fact-check using memory. '
  'Return JSON only with deliverable, fields, answer_structure, evidence_requirements, constraints, facets (name/query), and scope_changes. '
  'Remove every tentative answer or assumed fact not supplied by the user: names, dates, causes, results and applicability must remain questions to investigate. Fields describe needed attributes, not their guessed values. Search queries must not presuppose an unestablished answer. '
  'Preserve explicit constraints and unresolved inputs. Keep 2 to 6 distinct concise facets proportional to scope, with neutral search queries. Preserve the requested deliverable and choose evidence and presentation suited to it. Do not add implementation work, geographic coverage or other deliverables unless the request needs them. '
  'Apply repairs to the actual plan, then describe completed edits briefly in scope_changes. If already faithful, preserve the plan with an empty scope_changes list.',2600,background=True,thinking=True,response_schema=response_schema(audit=True))
  result=parse_json(checked);plan=normalize({**initial,**result},topic)
  changes=result.get('scope_changes',[])
  plan['scope_changes']=[str(x)[:300] for x in changes[:6]] if isinstance(changes,list) else []
  keys=('deliverable','fields','facets','answer_structure','evidence_requirements','constraints')
  if plan['scope_changes'] and all(plan[key]==initial[key] for key in keys):
   # Qwen sometimes explains the correct edits but returns the unchanged plan.
   # That is not a successful audit; apply and validate the actual plan once.
   repaired=await infer(request,user,json.dumps({'user_request':topic,'plan':plan}),
    'Apply the scope_changes to the actual plan now. Return JSON only with deliverable, fields, answer_structure, evidence_requirements, constraints, facets (name/query), and scope_changes. '
    'Do not merely repeat edit instructions. Preserve the user requested deliverable and constraints, keep 2 to 6 distinct facets, and do not seed answers absent from evidence.',2200,background=True,thinking=True,response_schema=response_schema(audit=True))
   actual=parse_json(repaired);revised=normalize({**plan,**actual},topic)
   if any(revised[key]!=initial[key] for key in keys):
    revised['scope_changes']=plan['scope_changes'];return revised
   plan['scope_changes']=[];plan['scope_review_unapplied']=True
  return plan
 except (ValueError,TypeError,AttributeError):return initial

def search_cycle(job_id):
 """A failed attempt before search must not consume an initial coverage facet."""
 from . import store
 with store.db() as c:
  return c.execute("SELECT count(*) FROM research_steps WHERE job=? AND trim(coalesce(query,''))!=''",(job_id,)).fetchone()[0]

def initial_step(plan,cycle,stagnant):
 """Honor each coverage facet once before adaptive follow-up; failed searches may adapt."""
 facets=plan.get('facets',[])
 if stagnant or cycle>=len(facets):return None
 facet=facets[cycle]
 return {'query':facet['query'],'question':'Coverage area: '+facet['name']+'. '+plan['deliverable'],'urls':[],'reason':'read'}
