// Research links select a run. All reads still go through the signed-in jobs API.
export const runId = value => typeof value==='string' && /^[a-f0-9]{32}$/i.test(value);

export function sourceURL(source) {
  try {
    const url=new URL(source?.url);
    if (['https:','http:'].includes(url.protocol)&&!url.username&&!url.password) return url;
  } catch {}
}

export function researchLink(href, origin=location.origin) {
  if (typeof href!=='string') return;
  try {
    const url=new URL(href,origin);
    if (url.origin!==origin || url.username || url.password || url.pathname!=='/' ||
        url.searchParams.get('full')!=='1' || url.searchParams.getAll('research').length!==1) return;
    const id=url.searchParams.get('research');
    if (runId(id)) return id;
  } catch {}
}

function unpack(value) {
  if (Array.isArray(value)) value=value.filter(part=>typeof part?.text==='string').map(part=>part.text).join('');
  try {
    for (let i=0;i<2&&typeof value==='string';i++) value=JSON.parse(value);
    return value;
  } catch {}
}

// Only pair actual start_research tool records. Never interpret answer text,
// search results, pasted examples or arbitrary tool outputs as a research job.
export function researchRuns(message,origin=location.origin) {
  if (message.role!=='assistant' || !Array.isArray(message.output)) return [];
  const calls=new Set(), runs=new Set();
  for (const item of message.output) {
    if (!item || (item.status && item.status!=='completed')) continue;
    if (item.type==='function_call' && item.name==='start_research') {
      const key=item.call_id||item.id;
      if (typeof key==='string' && key) calls.add(key);
    } else if (item.type==='function_call_output' && calls.has(item.call_id)) {
      const result=unpack(item.output);
      if (result?.error || !runId(result?.id)) continue;
      if (result.report_url!==undefined && researchLink(result.report_url,origin)!==result.id) continue;
      runs.add(result.id);
    }
  }
  return [...runs];
}
