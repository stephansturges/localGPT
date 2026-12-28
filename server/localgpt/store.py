"""Private durable research state. No dependency on the model's context window."""
import hashlib,json,os,re,sqlite3,time,uuid
from contextlib import contextmanager
from pathlib import Path
from runtime_paths import STATE
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
ROOT=STATE/'research'

def initialize():
 ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
 with db() as c:
  c.executescript('''
  CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,kb TEXT NOT NULL,topic TEXT NOT NULL,status TEXT NOT NULL,budget REAL NOT NULL,used REAL NOT NULL DEFAULT 0,cycle INTEGER NOT NULL DEFAULT 0,stagnant INTEGER NOT NULL DEFAULT 0,state TEXT NOT NULL DEFAULT '{}',error TEXT,created REAL NOT NULL,updated REAL NOT NULL,lease TEXT,lease_until REAL NOT NULL DEFAULT 0);
  CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,owner TEXT NOT NULL,url TEXT NOT NULL,original_url TEXT NOT NULL,title TEXT NOT NULL, UNIQUE(owner,url));
  CREATE TABLE IF NOT EXISTS revisions(id TEXT PRIMARY KEY,source TEXT NOT NULL,hash TEXT NOT NULL,text TEXT NOT NULL,fetched REAL NOT NULL,checked REAL NOT NULL,expires REAL NOT NULL,final_url TEXT NOT NULL,etag TEXT,modified TEXT,headers TEXT NOT NULL, UNIQUE(source,hash));
  CREATE TABLE IF NOT EXISTS reads(job TEXT NOT NULL,revision TEXT NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(job,revision));
  CREATE TABLE IF NOT EXISTS searches(owner TEXT NOT NULL,query TEXT NOT NULL,result TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(owner,query));
  CREATE TABLE IF NOT EXISTS publications(job TEXT NOT NULL,revision TEXT NOT NULL,file_id TEXT,status TEXT NOT NULL DEFAULT 'pending',PRIMARY KEY(job,revision));
  CREATE TABLE IF NOT EXISTS findings(job TEXT NOT NULL,cycle INTEGER NOT NULL,body TEXT NOT NULL,file_id TEXT,status TEXT NOT NULL DEFAULT 'pending',PRIMARY KEY(job,cycle));
  CREATE TABLE IF NOT EXISTS research_steps(job TEXT,cycle INTEGER,query TEXT,question TEXT,selected TEXT,accepted TEXT,errors TEXT,created REAL,PRIMARY KEY(job,cycle));
  CREATE TABLE IF NOT EXISTS research_runs(job TEXT,cycle INTEGER,detail TEXT,PRIMARY KEY(job,cycle));
  CREATE TABLE IF NOT EXISTS research_watches(root TEXT PRIMARY KEY,owner TEXT NOT NULL,latest TEXT UNIQUE,hours INTEGER,minutes REAL,remaining INTEGER,configured REAL);
  CREATE TABLE IF NOT EXISTS research_series(job TEXT PRIMARY KEY,root TEXT NOT NULL);
  CREATE INDEX IF NOT EXISTS jobs_by_library ON jobs(owner,kb,updated);
  CREATE TABLE IF NOT EXISTS edits(id TEXT PRIMARY KEY,owner TEXT NOT NULL,source TEXT NOT NULL,output TEXT NOT NULL,chat TEXT,mode TEXT NOT NULL,prompt TEXT NOT NULL,created REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS grounding_audits(id TEXT PRIMARY KEY,owner TEXT,kb TEXT,job TEXT,kind TEXT,chat_id TEXT,message_id TEXT,report TEXT,created REAL);
  CREATE VIRTUAL TABLE IF NOT EXISTS source_fts USING fts5(revision UNINDEXED,owner UNINDEXED,title,text,tokenize='unicode61 remove_diacritics 2');
  ''')
@contextmanager
def db():
 c=sqlite3.connect(ROOT/'research.sqlite3',timeout=30);c.row_factory=sqlite3.Row
 c.execute('PRAGMA journal_mode=WAL');c.execute('PRAGMA foreign_keys=ON')
 try:
  yield c;c.commit()
 except BaseException:c.rollback();raise
 finally:c.close()
def canonical(url):
 p=urlsplit(url)
 if p.scheme not in ('http','https') or not p.hostname or p.username or p.password:raise ValueError('Use a public HTTP(S) URL without credentials.')
 host=p.hostname.lower();port=p.port
 netloc=host if port in (None,80 if p.scheme=='http' else 443) else f'{host}:{port}'
 query=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','msclkid','msockid')]
 return urlunsplit((p.scheme,netloc,p.path or '/',urlencode(query),''))
def get_job(id,owner=None):
 with db() as c:r=c.execute('SELECT * FROM jobs WHERE id=?'+(' AND owner=?' if owner else ''),(id,owner) if owner else (id,)).fetchone()
 return dict(r) if r else None
def jobs(owner):
 with db() as c:return [dict(r) for r in c.execute('SELECT * FROM jobs WHERE owner=? ORDER BY created DESC',(owner,))]
def active_jobs(owner):
 with db() as c:return [dict(r) for r in c.execute("SELECT * FROM jobs WHERE owner=? AND status IN ('queued','running') ORDER BY created DESC",(owner,))]
def create(owner,kb,topic,minutes,*,initial_status="queued",reader="auto",job_id=None):
 if initial_status not in ("queued","paused"):raise ValueError("Invalid initial research state")
 id=job_id or uuid.uuid4().hex;now=time.time()
 with db() as c:
  prior=c.execute('SELECT state FROM jobs WHERE owner=? AND kb=? ORDER BY updated DESC LIMIT 1',(owner,kb)).fetchone()
  state={'offsets':json.loads(prior[0]).get('offsets',{})} if prior else {}
  if reader not in ('auto','browser','standard'):raise ValueError('Invalid page reader')
  if reader!='auto':state['reader']=reader
  state=json.dumps(state)
  c.execute('INSERT INTO jobs(id,owner,kb,topic,status,budget,created,updated,state) VALUES(?,?,?,?,?,?,?,?,?)',(id,owner,kb,topic,initial_status,minutes*60,now,now,state))
 return get_job(id)
def transition(id,owner,action,minutes=None):
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  r=c.execute('SELECT * FROM jobs WHERE id=? AND owner=?',(id,owner)).fetchone()
  if not r:raise ValueError('Research job not found.')
  if minutes and (action!='resume' or not 0<minutes<=10080):raise ValueError('Use additional time only when resuming.')
  if action=='cancel':c.execute('UPDATE research_watches SET remaining=0 WHERE owner=? AND latest=?',(owner,id))
  if action=='pause':status='paused'
  elif action=='cancel':status='cancelled'
  elif action=='resume':
   if r['used']>=r['budget']:
    from .auto_research import DEFAULT_MINUTES
    # Charge a fresh extension from actual usage even if the last cycle ran over.
    minutes=(minutes or DEFAULT_MINUTES)+(r['used']-r['budget'])/60
   status='queued'
   c.execute('UPDATE jobs SET stagnant=0 WHERE id=?',(id,))
  else:raise ValueError('Unknown action.')
  c.execute('UPDATE jobs SET status=?,budget=budget+?,error=NULL,updated=? WHERE id=?',(status,(minutes or 0)*60,time.time(),id))
 return get_job(id,owner)
def claim():
 now=time.time()
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  from .research_log import enqueue_due
  enqueue_due(c,now)
  r=c.execute("SELECT * FROM jobs WHERE status IN ('queued','running') AND lease_until<? AND used<budget ORDER BY updated LIMIT 1",(now,)).fetchone()
  if not r:return None
  lease=uuid.uuid4().hex;c.execute("UPDATE jobs SET status='running',lease=?,lease_until=?,updated=? WHERE id=?",(lease,now+1200,now,r['id']))
  return {**dict(r),'lease':lease}
def record_read(job,source,reason):
 """Only first observations enter the recovery and publication queues.

 The source archive tracks later checks. Duplicating these in reads would
 make library curation publish the old revision under each new job.
 """
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  if not c.execute('SELECT 1 FROM jobs WHERE id=? AND owner=? AND kb=? AND lease=?',
                   (job['id'],job['owner'],job['kb'],job['lease'])).fetchone():return False
  prior=c.execute('''SELECT 1 FROM reads d JOIN revisions r ON r.id=d.revision
     JOIN jobs j ON j.id=d.job WHERE j.kb=? AND j.owner=? AND r.hash=? LIMIT 1''',
     (job['kb'],job['owner'],source['hash'])).fetchone()
  if prior:return False
  c.execute('INSERT INTO reads VALUES(?,?,?,?)',(job['id'],source['id'],reason,time.time()))
  return True
def finish_step(id,lease,seconds,state,progress=True,error=None,*,trace=None):
 with db() as c:
  c.execute('BEGIN IMMEDIATE')
  r=c.execute('SELECT * FROM jobs WHERE id=? AND lease=?',(id,lease)).fetchone()
  if not r:return
  stagnant=0 if progress else r['stagnant']+1;used=r['used']+seconds
  status=r['status']
  if status not in ('paused','cancelled'):
   status='failed' if error else 'completed' if used>=r['budget'] else 'stalled' if stagnant>=5 else 'queued'
  if trace is not None:
   detail,query,question,selected,accepted,errors=trace
   c.execute('INSERT OR REPLACE INTO research_runs VALUES(?,?,?)',(id,r['cycle'],json.dumps(detail)))
   c.execute('INSERT OR REPLACE INTO research_steps VALUES(?,?,?,?,?,?,?,?)',
             (id,r['cycle'],query,question[:1500],json.dumps(selected),json.dumps(accepted),json.dumps(errors),time.time()))
  c.execute('UPDATE jobs SET status=?,used=?,cycle=cycle+1,stagnant=?,state=?,error=?,lease=NULL,lease_until=0,updated=? WHERE id=? AND lease=?',(status,used,stagnant,json.dumps(state),error,time.time(),id,lease))
def cached(owner,url):
 with db() as c:
  r=c.execute('SELECT r.*,s.url,s.original_url,s.title FROM sources s JOIN revisions r ON r.source=s.id WHERE s.owner=? AND s.url=? ORDER BY r.checked DESC LIMIT 1',(owner,canonical(url))).fetchone()
 return dict(r) if r else None
def save_source(owner,url,final_url,title,text,headers,ttl,original_url=None):
 now=time.time();url=canonical(url);h=hashlib.sha256(text.encode()).hexdigest()
 with db() as c:
  c.execute('INSERT OR IGNORE INTO sources VALUES(?,?,?,?,?)',(uuid.uuid4().hex,owner,url,original_url or url,title))
  s=c.execute('SELECT id FROM sources WHERE owner=? AND url=?',(owner,url)).fetchone()[0]
  old=c.execute('SELECT id FROM revisions WHERE source=? AND hash=?',(s,h)).fetchone();rid=old[0] if old else uuid.uuid4().hex
  c.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source,hash) DO UPDATE SET checked=excluded.checked,expires=excluded.expires,etag=excluded.etag,modified=excluded.modified,headers=excluded.headers',
   (rid,s,h,text,now,now,now+ttl,final_url,headers.get('etag'),headers.get('last-modified'),json.dumps(headers)))
  if not old:c.execute('INSERT INTO source_fts VALUES(?,?,?,?)',(rid,owner,title,text))
 return cached(owner,url)
def search_archive(owner,query,limit=5):
 words=re.findall(r'\w+',query)[:16]
 if not words:return []
 match=' OR '.join('"'+w+'"' for w in words)
 with db() as c:
  rows=c.execute('SELECT r.id,s.url,s.title,r.fetched,r.checked,snippet(source_fts,3,\'\',\'\',\' … \',64) AS excerpt FROM source_fts JOIN revisions r ON r.id=source_fts.revision JOIN sources s ON s.id=r.source WHERE source_fts MATCH ? AND source_fts.owner=? AND r.id=(SELECT id FROM revisions WHERE source=s.id ORDER BY checked DESC LIMIT 1) ORDER BY rank LIMIT ?',(match,owner,limit)).fetchall()
 return [dict(r) for r in rows]
def read_revision(owner,id,offset=0,limit=12000,*,link_query=''):
 with db() as c:r=c.execute('SELECT r.*,s.url,s.original_url,s.title FROM revisions r JOIN sources s ON r.source=s.id WHERE r.id=? AND s.owner=?',(id,owner)).fetchone()
 if not r:raise ValueError('Source not found.')
 d=dict(r);content=d.pop('text')
 metadata=json.loads(d['headers']);links=metadata.pop('discovered_links',[])
 d['headers']=json.dumps(metadata)
 from .discovery import select_links
 selected_links=select_links(links,link_query,20)
 d.update(text=content[offset:offset+limit],offset=offset,next_offset=offset+limit if offset+limit<len(content) else None,total_chars=len(content),discovered_links=selected_links,discovered_link_count=len(links),discovered_links_limited=len(selected_links)<len(links))
 return d
def relevant_revision(owner,id,query,limit=12000,*,focus=None):
 """Select literal passages from the complete owner-scoped archived revision."""
 from .passages import excerpt,balanced_excerpt
 source=read_revision(owner,id,limit=2_000_000,link_query=query)
 return {**source,**(balanced_excerpt(source['text'],[query,focus],limit) if focus else excerpt(source['text'],query,limit))}
def forget(owner,source):
 with db() as c:
  if not c.execute('SELECT 1 FROM sources WHERE id=? AND owner=?',(source,owner)).fetchone():raise ValueError('Source not found.')
  c.execute('DELETE FROM source_fts WHERE revision IN (SELECT id FROM revisions WHERE source=?)',(source,))
  c.execute('DELETE FROM revisions WHERE source=?',(source,));c.execute('DELETE FROM sources WHERE id=?',(source,))

def enabled(feature):
 path=ROOT/'features.json'
 if not path.exists():return True
 try:return json.loads(path.read_text()).get(feature,True) is True
 except (ValueError,OSError):return False


def purge_owner(owner):
 """Remove deployment-owned data after the native owner account is deleted."""
 with db() as c:
  c.execute('DELETE FROM source_fts WHERE owner=?',(owner,))
  c.execute('DELETE FROM revisions WHERE source IN (SELECT id FROM sources WHERE owner=?)',(owner,))
  c.execute('DELETE FROM sources WHERE owner=?',(owner,))
  c.execute('DELETE FROM research_series WHERE root IN (SELECT root FROM research_watches WHERE owner=?)',(owner,))
  c.execute('DELETE FROM research_watches WHERE owner=?',(owner,))
  for table in ('reads','publications','findings','research_steps','research_runs'):
   c.execute(f'DELETE FROM {table} WHERE job IN (SELECT id FROM jobs WHERE owner=?)',(owner,))
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='source_reviews'").fetchone():c.execute('DELETE FROM source_reviews WHERE kb IN (SELECT kb FROM jobs WHERE owner=?)',(owner,))
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='curations'").fetchone():c.execute('DELETE FROM curations WHERE owner=?',(owner,))
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_checks'").fetchone():c.execute('DELETE FROM evidence_checks WHERE owner=?',(owner,))
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='grounding_audits'").fetchone():c.execute('DELETE FROM grounding_audits WHERE owner=?',(owner,))
  if c.execute("SELECT 1 FROM sqlite_master WHERE name='publication_detachments'").fetchone():c.execute('DELETE FROM publication_detachments WHERE owner=?',(owner,))
  for table in ('jobs','searches','edits'):c.execute(f'DELETE FROM {table} WHERE owner=?',(owner,))


def activity(job,message):
 if not job.get('lease'):return
 with db() as c:c.execute("UPDATE jobs SET state=json_set(state,'$.phase',?,'$.phase_started',?) WHERE id=? AND lease=? AND status='running'",(message[:300],time.time(),job['id'],job['lease']))
