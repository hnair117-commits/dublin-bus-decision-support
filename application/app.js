'use strict';
const $=s=>document.querySelector(s);let latest=null,history=null,loading=null,historyLoading=null,questionSerial=0,refreshQueue=Promise.resolve();
const API=(window.APP_API_BASE||'').replace(/\/$/,'');
const pct=x=>(100*x).toFixed(2)+'%';
const time=x=>x?new Date(x*1000).toLocaleString('en-IE',{timeZone:'Europe/Dublin',dateStyle:'medium',timeStyle:'medium'}):'Unavailable';
function loadHistory(){
 if(history)return Promise.resolve(history);
 if(!historyLoading)historyLoading=fetch('historical_summary.json').then(r=>{if(!r.ok)throw Error('Historical summary unavailable.');return r.json()}).then(data=>history=data).finally(()=>{historyLoading=null});
 return historyLoading;
}
function load(){
 if(!loading)loading=loadOnce().finally(()=>{loading=null});
 return loading;
}
function refreshHistoricalInputs(serial){
 const status=$('#question-refresh');status.hidden=false;status.textContent='Sheet and NTA refresh pending. The historical answer does not depend on this refresh.';
 refreshQueue=refreshQueue.catch(()=>{}).then(async()=>{
  if(loading)await loading;
  const ok=await load();
  if(serial!==questionSerial)return;
  if(!ok){status.textContent='Sheet and live-input refresh failed or is unavailable: '+$('#status').textContent;return}
  const snapshot=latest.simulation.snapshot,stale=latest.simulation.stale;
  let live;
  if(latest.feed_error||!snapshot)live='NTA feed unavailable'+(latest.feed_error?': '+latest.feed_error:'')+(snapshot?'; cached feed timestamp '+time(snapshot)+(stale?' (stale)':' (within freshness limit)'):'');
  else live=(latest.cached?'NTA feed cached':'NTA feed retrieved')+'; feed timestamp '+time(snapshot)+(stale?' (stale)':' (fresh)');
  status.textContent='Sheet refreshed; '+live+'.'+(latest.static_error?' '+latest.static_error:'');
 });
}
async function loadOnce(){
 $('#refresh').disabled=true;$('#status').textContent='Checking the Sheet and live feed…';
 try{
  const [response]=await Promise.all([fetch(API+'/api/plan',{cache:'no-store'}),loadHistory()]);
  if(!response.ok){let detail;try{detail=(await response.json()).error}catch(_){}throw Error(detail||'The published Sheet or decision service is unavailable. Recommendations are suspended.')}
  latest=await response.json();
  render();return true;
 }catch(e){latest=null;$('#status').textContent=e.message;$('#mode-banner').className='mode-banner';$('#mode-banner').textContent='DATA UNAVAILABLE — Current actual and rehearsal settings could not be checked.';$('#table-mode').textContent='Current results unavailable';$('#routes').replaceChildren();const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=6;td.textContent='Data unavailable. No route has been classified or allocated.';tr.append(td);$('#routes').append(tr);for(const id of ['attention','slots','allocated','feedtime'])$('#'+id).textContent='—';$('#cache').textContent='Source unavailable';return false}
 finally{$('#refresh').disabled=false}
}
function render(){
 const p=latest.simulation,actual=latest.actual;let rows=[...p.routes].sort((a,b)=>(a.rank??999)-(b.rank??999)||a.route_id.localeCompare(b.route_id));
 const rehearsal=p.routes.some(r=>r.rehearsal);$('#mode-banner').className='mode-banner'+(rehearsal?' rehearsal':'');$('#mode-banner').textContent=rehearsal?'REHEARSAL ACTIVE — The table shows simulated settings. Actual results remain separate; ask “Show the rehearsal what-if” to compare.':'ACTUAL MODE — No rehearsal overrides are active. Recommendations use current available forecasts and Sheet settings.';$('#table-mode').textContent=rehearsal?'Rehearsal results · simulated overrides applied':'Actual results · no rehearsal overrides';
 $('#attention').textContent=p.routes.filter(r=>r.status==='Intervene Now').length;$('#slots').textContent=p.capacity??'Unknown';$('#allocated').textContent=p.routes.filter(r=>r.allocated).length;$('#feedtime').textContent=time(p.snapshot);
 $('#cache').textContent=(latest.cached?'Cached · ':'')+(p.stale?'stale or unavailable':'fresh')+' · Irish time';
 let messages=[];if(latest.feed_error)messages.push(latest.feed_error);if(latest.static_error)messages.push(latest.static_error);if(p.stale)messages.push('Feed is stale or unavailable; decisions are suspended.');if(p.capacity===null)messages.push('Conflicting or invalid shared slot values: allocation suspended.');if(p.routes.some(r=>r.rehearsal))messages.push('Rehearsal values are active: the table shows a simulation.');
 $('#status').textContent=messages.length?messages.join(' '):'Latest available forecasts and Sheet settings have been checked. Select a route for details.';
 const body=$('#routes');body.replaceChildren();
 for(const r of rows){let tr=document.createElement('tr'),name=document.createElement('button');name.textContent=r.name;name.onclick=()=>answerRoute(r.route_id);let td=document.createElement('td');td.append(name);tr.append(td);
  td=document.createElement('td');let badge=document.createElement('span');badge.className='badge '+(r.status==='Intervene Now'?'intervene':r.status==='Watch'?'watch':r.status==='Insufficient data'?'insufficient':r.status==='Invalid settings'?'invalid':'');badge.textContent=r.status;td.append(badge);tr.append(td);
  td=document.createElement('td');let road=document.createElement('span');road.className='road '+({'Normal':'normal-road','Watch':'watch-road','Intervene Now':'intervene-road'}[r.status]||'unknown-road');road.setAttribute('aria-label','Illustrative spacing: '+r.status);if(['Normal','Watch','Intervene Now'].includes(r.status)){road.append(document.createElement('i'),document.createElement('i'))}else{road.textContent='?  ?'}td.append(road);tr.append(td);
  for(const text of [String(r.intervene_pairs),pct(r.history.intervene_rate)+' ('+r.history.intervene_pairs+'/'+r.history.eligible_pairs+')',r.allocated?'Allocated':r.status==='Intervene Now'?'Not allocated':'—']){td=document.createElement('td');td.textContent=text;tr.append(td)}body.append(tr)
 }
}
function describe(r){return `${r.name}: ${r.status}${r.rehearsal?' (rehearsal)':''}. ${r.intervene_pairs} qualifying distinct pairs; ${r.eligible_pairs} eligible ordinary pairs. ${r.allocated?'Allocated a review slot.':r.status==='Intervene Now'?'Requires attention; no slot allocated.':'No Intervene review slot allocated.'}\nHistorical Intervene: ${r.history.intervene_pairs}/${r.history.eligible_pairs} pairs (${pct(r.history.intervene_rate)}).${r.history.small_sample?' Small historical sample: interpret with care.':''}\nSmallest qualifying gap: ${r.min_gap_seconds===null?'unavailable':(r.min_gap_seconds/60).toFixed(2)+' minutes'}. Possible overtaking observations: ${r.overtakes}.\nSettings origin: ${r.settings_origin||'not specified'}. Sheet note: ${r.notes||'(none)'}. ${r.problems.join('; ')}`}
async function answerRoute(id){$('#answer').textContent='Checking the latest data…';$('#ai').hidden=true;if(!await load()){$('#answer').textContent='Unable to refresh the Sheet or service. No decision is available.';return}let r=latest.simulation.routes.find(x=>x.route_id===id);$('#answer').textContent=describe(r)}
function answer(q){
 const t=q.toLowerCase();
 if(/(?:staff|salary|driver|accident|actual arrival|confirmed|fare|ticket)/.test(t))return 'That question is outside this tool’s scope. The data do not establish actual arrivals, staffing, accidents or fares; refer it to the relevant manager or data owner.';
 if(/(?:hour|time of day|operating time)/.test(t)){let sorted=[...history.hourly_all_routes].filter(r=>r.eligible_pairs>0).sort((a,b)=>b.intervene_rate-a.intervene_rate).slice(0,3);return 'Highest observed historical feed hours (Irish time):\n'+sorted.map((r,i)=>{const [date,start]=r.snapshot_hour_irish.split(' '),end=String((Number(start.slice(0,2))+1)%24).padStart(2,'0')+':00';return `${i+1}. ${date}, ${start}–${end}: ${r.intervene_pairs}/${r.eligible_pairs} eligible pairs (${pct(r.intervene_rate)})`}).join('\n')+'\nThese are historical observations, not predictions or evidence of recurring patterns. Collection gaps and uneven coverage apply.'}
 if(/(?:histor|past|previous|highest proportion)/.test(t)){let rows=[...history.routes].sort((a,b)=>b.intervene_rate-a.intervene_rate);return 'Historical Intervene proportion among the selected routes:\n'+rows.map((r,i)=>`${i+1}. ${r.route_name}: ${r.intervene_pairs}/${r.eligible_pairs} (${pct(r.intervene_rate)})${r.small_sample?' — small sample':''}`).join('\n')+'\nPairs are counted once across stops and polls; exposure and coverage differ.'}
 const p=latest.simulation;
 if(/(?:what.if|rehears|simulat)/.test(t)){let changed=p.routes.filter(r=>r.rehearsal);return changed.length?'Sheet rehearsal is active. Actual and simulated results:\n'+changed.map(r=>{let a=latest.actual.routes.find(x=>x.route_id===r.route_id);return `${r.name}: actual ${a.status}, ${a.allocated?'allocated':'not allocated'}; rehearsal ${r.status}, ${r.allocated?'allocated':'not allocated'}.`}).join('\n')+'\nAll allocations are recalculated; synthetic gaps are unknown.':'Both Sheet rehearsal columns are currently blank. Enter rehearsal values in the Sheet and ask again; actual data is never overwritten.'}
 let route=p.routes.find(r=>new RegExp('(?:^|[^a-z0-9])'+r.name.toLowerCase()+'(?:$|[^a-z0-9])').test(t));if(route)return describe(route);
 if(/(?:which|priority|priorit|review|decision|plan|recommend|attention)/.test(t))return 'Current route recommendations:\n'+[...p.routes].sort((a,b)=>(a.rank??999)-(b.rank??999)).map(r=>`${r.name}: ${r.status}; ${r.intervene_pairs} qualifying pairs; ${r.allocated?'allocated':'not allocated'}`).join('\n')+'\nThe manager makes the final decision.';
 return 'I can explain current route priorities, an individual route, historical route proportions, historical feed hours, or Sheet rehearsal values. Other questions are outside scope.';
}
$('#refresh').onclick=load;
$('#question-form').onsubmit=async e=>{e.preventDefault();const q=$('#question').value.trim();if(!q)return;const serial=++questionSerial;$('#question-refresh').hidden=true;$('#answer').textContent='Checking the latest data…';$('#ai').hidden=false;$('#ai').textContent='AI explanation: waiting for the calculated answer…';const t=q.toLowerCase(),historical=!/(?:staff|salary|driver|accident|actual arrival|confirmed|fare|ticket)/.test(t)&&/(?:hour|time of day|operating time|histor|past|previous|highest proportion)/.test(t);if(historical){refreshHistoricalInputs(serial);try{await loadHistory()}catch(_){$('#answer').textContent='Historical summary unavailable.';$('#ai').textContent='AI explanation unavailable because the calculated answer is unavailable.';return}}else if(!await load()){ $('#answer').textContent=$('#status').textContent+' No decision is available.';$('#ai').textContent='AI explanation unavailable because the calculated answer is unavailable.';return}const result=answer(q);$('#answer').textContent=result;$('#ai').textContent='AI explanation: contacting Gemini…';try{const res=await fetch(API+'/api/explain',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q,answer:result})});if(!res.ok){$('#ai').textContent=`AI explanation unavailable: the service returned HTTP ${res.status}. The calculated answer above is still available.`;return}const data=await res.json();if(data.status==='ok'&&data.explanation){$('#ai').textContent='AI explanation ('+(data.model||'Gemini')+'; verify against the calculated answer above):\n'+data.explanation}else{$('#ai').textContent='AI explanation unavailable: '+(data.message||'The service did not provide a reason.')+' The calculated answer above is still available.'}}catch(_){$('#ai').textContent='AI explanation unavailable: the browser could not reach the explanation service. The calculated answer above is still available.'}};
document.querySelectorAll('[data-q]').forEach(b=>b.onclick=()=>{$('#question').value=b.dataset.q;$('#question-form').requestSubmit()});
load();
