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
const historical={routes:[route.history],hourly_all_routes:[]};
let responseMode='success',explainCalls=0,posted=null;
const context={window:{APP_API_BASE:''},document:{querySelector:node,querySelectorAll:()=>[],createElement:()=>node('made-'+Math.random())},console,Date,RegExp,Promise,fetch:async(url,options)=>{
 if(url==='/api/plan')return {ok:true,json:async()=>({actual:plan,simulation:plan,cached:false})};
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
})().catch(err=>{console.error(err);process.exitCode=1});
