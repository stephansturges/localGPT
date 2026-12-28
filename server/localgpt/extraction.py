"""Extract the actual document, excluding surrounding recommendation widgets."""
import re
import io
import shutil
import subprocess
VERSION=5  # Standards-aware HTML parsing preserves sections following void image elements.
def html_document(raw,base_url=''):
 from .html_evidence import document
 return document(raw,base_url)

def html_text(raw):
 title,text,_=html_document(raw)
 return title,text

def layout_columns(layout):
 """Separate adjacent tables only when an empty gutter proves a safe text split."""
 lines=layout.splitlines();width=max(map(len,lines),default=0)
 paired=next((line for line in lines if re.fullmatch(r'\s*Table\s+(?:\d+|[IVX]+)\s{6,}Table\s+(?:\d+|[IVX]+)\s*',line,re.I)),None)
 if paired is None:return [layout.rstrip()]
 captions=list(re.finditer(r'Table\s+(?:\d+|[IVX]+)',paired,re.I))
 lo=max(captions[0].end(),int(width*.35));hi=min(captions[1].start(),int(width*.65))
 empty=[column for column in range(lo,hi) if all(column>=len(line) or line[column].isspace() for line in lines)]
 gaps=[]
 for column in empty:
  if gaps and column==gaps[-1][-1]+1:gaps[-1].append(column)
  else:gaps.append([column])
 gaps=[gap for gap in gaps if len(gap)>=2]
 if not gaps:return [layout.rstrip()]
 gap=max(gaps,key=lambda g:(len(g),-abs(sum(g)/len(g)-width/2)));cut=gap[len(gap)//2]
 return ['\n'.join(line[:cut].rstrip() for line in lines).strip('\n'),
         '\n'.join(line[cut:].rstrip() for line in lines).strip('\n')]

def pdf_text(raw):
 """Readable Unicode prose, with an additional physical view for table pages."""
 from pypdf import PdfReader
 doc=PdfReader(io.BytesIO(raw));title=str((doc.metadata or {}).get('/Title') or '')[:500]
 binary=shutil.which('pdftotext')
 if binary:
  try:
   def extract(layout=False):
    command=[binary,'-f','1','-l','500','-enc','UTF-8',*(['-layout'] if layout else []),'-','-']
    result=subprocess.run(command,input=bytes(raw),capture_output=True,timeout=45,check=True)
    return result.stdout.decode('utf-8').split('\f')
   prose=extract();physical=extract(True);pages=[]
   for index,text in enumerate(prose):
    if not text.strip():continue
    body=f'[Page {index+1}]\n'+text.strip()
    layout=physical[index] if index<len(physical) else ''
    # Prose stays in reading order. A physical view of table pages preserves
    # associations between names, metrics and statuses in separate columns.
    if re.search(r'(?im)^\s*Table\s+[0-9IVX]+\b',layout):
     columns=layout_columns(layout)
     body+=f'\n\n[Page {index+1}: physical layout for table context]\n'
     body+='\n\n'.join((f'[Column {column+1} of {len(columns)}]\n' if len(columns)>1 else '')+text for column,text in enumerate(columns))
    pages.append(body)
   if pages:return title,'\n\n'.join(pages)
  except (OSError,subprocess.SubprocessError,UnicodeError):pass
 return title,'\n\n'.join(f'[Page {i+1}]\n'+(page.extract_text() or '') for i,page in enumerate(doc.pages[:500]))
