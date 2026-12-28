"""One bounded LangGraph step at a time, persisted locally; no external tracing."""
import os
os.environ['LANGCHAIN_TRACING_V2']='false';os.environ['LANGSMITH_TRACING']='false'
import asyncio,json,sqlite3,time
from pathlib import Path
from typing import TypedDict
import httpx
from langgraph.graph import StateGraph,START,END
from langgraph.checkpoint.sqlite import SqliteSaver
from runtime_paths import STATE
ROOT=STATE/'worker'
class State(TypedDict,total=False):
 id:str
 lease:str
 result:dict
async def main():
 (ROOT/'data').mkdir(mode=0o700,exist_ok=True)
 key=(ROOT/'worker_key.txt').read_text().strip()
 async with httpx.AsyncClient(base_url='http://127.0.0.1:8080/api/localgpt/internal',headers={'Authorization':'Bearer '+key},timeout=1100,trust_env=False) as client:
  # The HTTP work unit is idempotent by lease. A lost response cannot duplicate a completed cycle.
  def run_step(state):
   with httpx.Client(timeout=1100,trust_env=False) as sync:
    r=sync.post('http://127.0.0.1:8080/api/localgpt/internal/step/'+state['id'],headers={'Authorization':'Bearer '+key},json={'lease':state['lease']});r.raise_for_status();return {'result':r.json()}
  with SqliteSaver.from_conn_string(str(ROOT/'data/checkpoints.sqlite3')) as saver:
   graph=StateGraph(State);graph.add_node('research_cycle',run_step);graph.add_edge(START,'research_cycle');graph.add_edge('research_cycle',END);app=graph.compile(checkpointer=saver)
   last_cleanup=0.0
   while True:
    try:
     if time.monotonic()-last_cleanup>60:
      r=await client.get('/checkpoints');r.raise_for_status();jobs=r.json()
      with sqlite3.connect(ROOT/'data/checkpoints.sqlite3') as db:
       threads=[r[0] for r in db.execute('SELECT DISTINCT thread_id FROM checkpoints')]
       for thread in threads:
        job_id,cycle=thread.rsplit(':',1)
        if job_id not in jobs or int(cycle)<jobs[job_id]-2:
         db.execute('DELETE FROM checkpoints WHERE thread_id=?',(thread,))
         db.execute('DELETE FROM writes WHERE thread_id=?',(thread,))
      last_cleanup=time.monotonic()
     r=await client.post('/next');r.raise_for_status();job=r.json()
     if job.get('id'):
      result=await asyncio.to_thread(app.invoke,{'id':job['id'],'lease':job['lease']},{'configurable':{'thread_id':job['id']+':'+str(job['cycle'])}})
      print(json.dumps({'job':job['id'],'cycle':job['cycle'],'status':result['result']['status']}),flush=True)
     else:await asyncio.sleep(5)
    except Exception as e:
     print(json.dumps({'worker_error':type(e).__name__}),flush=True);await asyncio.sleep(15)
asyncio.run(main())
