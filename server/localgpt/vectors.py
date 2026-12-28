"""Reuse already-generated Chroma vectors when publishing a research file."""
import asyncio,logging

def _copy(client,file_id,kb):
 source=client.get_collection(name='file-'+file_id,embedding_function=None)
 count=source.count()
 if not count:return 0
 target=client.get_or_create_collection(name=kb,metadata={'hnsw:space':'cosine'},embedding_function=None)
 copied=0
 for offset in range(0,count,500):
  page=source.get(limit=500,offset=offset,include=['documents','metadatas','embeddings'])
  if not page['ids']:continue
  if page['embeddings'] is None or any(m.get('file_id')!=file_id for m in page['metadatas']):raise ValueError('Invalid source vector ownership metadata')
  target.upsert(ids=page['ids'],documents=page['documents'],metadatas=page['metadatas'],embeddings=page['embeddings'])
  copied+=len(page['ids'])
 if copied!=count:raise ValueError('Incomplete vector copy; retry publication')
 return copied
async def copy_file(file_id,kb):
 from open_webui.retrieval.vector.factory import get_vector_db_client
 from open_webui.retrieval.vector.dbs.chroma import ChromaClient
 backend=await get_vector_db_client() if asyncio.iscoroutinefunction(get_vector_db_client) else get_vector_db_client()
 if not isinstance(backend,ChromaClient):return False
 count=await asyncio.to_thread(_copy,backend.client,file_id,kb)
 if not count:return False
 logging.getLogger('localgpt.vectors').info('Reused %s existing embeddings for a research library file',count)
 return True
