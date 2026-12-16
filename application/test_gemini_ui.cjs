// Minimal DOM/fetch integration check: no API keys or external requests.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const nodes = new Map();
function node(id) {
  if (!nodes.has(id)) nodes.set(id, {id, textContent:'', value:'', hidden:true, disabled:false, children:[], append(...x){this.children.push(...x)}, replaceChildren(...x){this.children=[...x]}});
  return nodes.get(id);
}
const route = {route_id:'1_43_c_a',name:'43',status:'Normal',eligible_pairs:1,intervene_pairs:0,allocated:false,rehearsal:false,min_gap_seconds:null,overtakes:0,notes:'',settings_origin:'fictional',problems:[],history:{intervene_pairs:2,eligible_pairs:39,intervene_rate:2/39,small_sample:true}};
const plan={routes:[route],capacity:3,stale:false,snapshot:1797321486};
const historical={routes:[{...route.history,route_name:'43'}],hourly_all_routes:[{snapshot_hour_irish:'2026-12-15 09:00',intervene_pairs:2,eligible_pairs:10,intervene_rate:0.2}]};
let responseMode='success',explainCalls=0,posted=null,planCalls=0,planMode='success',releasePlan;
const context={window:{APP_API_BASE:''},document:{querySelector:node,querySelectorAll:()=>[],createElement:()=>node('made-'+Math.random())},console,Date,RegExp,Promise,fetch:async(url,options)=>{
 if(url==='/api/plan'){planCalls++;if(planMode==='delayed')await new Promise(resolve=>{releasePlan=resolve});if(planMode==='busy')return {ok:false,status:503,json:async()=>({error:'Service busy; retry shortly'})};return {ok:true,json:async()=>({actual:plan,simulation:plan,cached:planMode==='cached',feed_error:planMode==='unavailable'?'NTA request failed':null})}}
 if(url==='historical_summary.json')return {ok:true,json:async()=>historical};
 if(url==='/api/explain'){
  explainCalls++;posted=JSON.parse(options.body);
  if(responseMode==='network')throw Error('offline');
  if(responseMode==='http')return {ok:false,status:503};
  if(responseMode==='provider')return {ok:true,json:async()=>({status:'unavailable',message:'Gemini quota or rate limit was reached.'})};
  return {ok:true,json:async()=>({status:'ok',model:'test-model',explanation:'Forecast-based explanation.'})};
 }
 throw Error('unexpected URL');
}};
vm.createContext(context);vm.runInContext(fs.readFileSync(require('path').join(__dirname,'app.js'),'utf8'),context);
(async()=>{
 await new Promise(resolve=>setTimeout(resolve,0));
 node('#question').value='Why is route 43 currently classified as Normal?';
 for(const mode of ['success','provider','http','network']){
  responseMode=mode;await node('#question-form').onsubmit({preventDefault(){}});
  assert(node('#answer').textContent.includes('43: Normal'));assert.strictEqual(node('#ai').hidden,false);
  if(mode==='success'){assert(node('#ai').textContent.includes('Forecast-based explanation.'));assert(posted.answer.includes('43: Normal'))}
  else assert(node('#ai').textContent.includes('unavailable'));
 }
 assert.strictEqual(explainCalls,4);console.log('PASS: submitted question calls Gemini endpoint and renders success, provider, HTTP and network results');
 planMode='busy';const before=planCalls;
 for(const [question,expected] of [['Which routes exhibited the highest proportion of predicted bunching historically?','Historical Intervene proportion'],['During which operating hours were predicted bunching risks most prevalent?','Highest observed feed hour']]){
  node('#question').value=question;await node('#question-form').onsubmit({preventDefault(){}});await vm.runInContext('refreshQueue',context);assert(node('#answer').textContent.includes(expected));assert(node('#question-refresh').textContent.includes('failed or is unavailable'));
 }
 assert.strictEqual(planCalls,before+2,'Each historical question must request the live plan');
 planMode='delayed';node('#question').value='Which routes have the highest historical bunching?';await node('#question-form').onsubmit({preventDefault(){}});assert(node('#answer').textContent.includes('Historical Intervene proportion'));assert(node('#question-refresh').textContent.includes('pending'));planMode='cached';releasePlan();await vm.runInContext('refreshQueue',context);assert(node('#question-refresh').textContent.includes('NTA feed cached'));assert(node('#question-refresh').textContent.includes('Sheet refreshed'));
 planMode='unavailable';node('#question').value='Which hours had the most bunching?';await node('#question-form').onsubmit({preventDefault(){}});await vm.runInContext('refreshQueue',context);assert(node('#question-refresh').textContent.includes('NTA feed unavailable'));
 planMode='success';node('#question').value='Which hours had the most bunching?';await node('#question-form').onsubmit({preventDefault(){}});await vm.runInContext('refreshQueue',context);assert(node('#question-refresh').textContent.includes('NTA feed retrieved'));assert(node('#question-refresh').textContent.includes('(fresh)'));
 plan.stale=true;planMode='cached';node('#question').value='Which hours had the most bunching?';await node('#question-form').onsubmit({preventDefault(){}});await vm.runInContext('refreshQueue',context);assert(node('#question-refresh').textContent.includes('cached'));assert(node('#question-refresh').textContent.includes('(stale)'));plan.stale=false;
 planMode='busy';node('#question').value='Which routes need priority attention now?';await node('#question-form').onsubmit({preventDefault(){}});assert(node('#answer').textContent.includes('Service busy; retry shortly'));
 planMode='success';node('#question').value='Which routes need priority attention now?';await node('#question-form').onsubmit({preventDefault(){}});assert(node('#answer').textContent.includes('Current route recommendations'));
 const count=planCalls;await vm.runInContext('Promise.all([load(),load()])',context);assert.strictEqual(planCalls,count+1,'Overlapping refreshes should share one plan request');
 console.log('PASS: three business questions; historical answers survive plan failure and live errors remain visible');
})().catch(err=>{console.error(err);process.exitCode=1});
