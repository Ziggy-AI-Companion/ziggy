// Run inside an isolated browser document; real care/conversation functions, mocked I/O.
globalThis.runCareUITests=async function(sources){
  const setup=`
  let checks=0;const assert=(x,m)=>{checks++;if(!x)throw Error(m)};
  const elements=new Map();const $=id=>{if(!elements.has(id))elements.set(id,{value:'',checked:false,hidden:false,textContent:'',children:[],style:{},classList:{add(){},remove(){},toggle(){}},append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},scrollIntoView(){}});return elements.get(id)};
  const document={getElementById:$,createElement:()=>({append(){},scrollIntoView(){},classList:{},textContent:''})};
  const window={addEventListener(){}};const setInterval=()=>1,setTimeout=()=>1,clearTimeout=()=>{};
  const action=(id,fn)=>{$(id).onclick=fn};const confirm=()=>true;
  let calls=[],phase='ready',localBusy=false,lastJob=null,jobStarted=0,stream=null;
  const ignoredJobs=new Set();let monitor={enabled:false,pendingQuestion:null};
  const safetyUI={data:null};const monitorBusy=()=>false;
  const speak=async(...x)=>{calls.push({path:'speak',args:x})};
  let submitSafetyReply=async()=>false;
  const api=async(path,body)=>{calls.push({path,body});return path==='care'?{profile:{name:'',wake:'',sleep:'',time_zone:'UTC',reminders:[]}}:path==='gemini'?{enabled:false,daily_limit:50,model:'test'}:{job:1,reminders:[]}};
  `;
  const tests=`
  await Promise.resolve();await Promise.resolve();calls=[];
  careUI.session='test-session';
  await submitChat('Call me Jordan.');
  const sent=calls.find(x=>x.path==='analyze').body;
  assert(sent.care_session==='test-session','Interview routed to profile worker');
  assert(sent.model_routing===false&&!sent.frame,'Profile interview never requests camera');
  assert(sent.history.length===0,'Interview excludes conversation history');
  acceptCareResult({draft:{name:'Jordan',wake:'07:00',sleep:'22:00',time_zone:'UTC',reminders:[]}});
  assert(careUI.session==='test-session','Draft does not complete interview');
  acceptCareResult({done:true,profile:{name:'Jordan',wake:'07:00',sleep:'22:00',time_zone:'UTC',reminders:[]}});
  assert(careUI.session===null,'Saved profile ends interview');
  $('careConfirm').checked=false;
  let failed=false;try{await $('careSave').onclick()}catch(e){failed=true}
  assert(failed&&!calls.some(x=>x.path==='care/save'),'Cannot save without displayed confirmation');
  careUI.cloud={pending:{node:{textContent:'Waiting'}}};
  phase='ready';chatJob=null;
  await submitChat('New question');assert(careUI.cloud===null,'A new typed question cancels display of a stale cloud answer');
  careUI.session='active';safetyUI.data={incident:{id:'alarm',state:'checking'}};
  globalThis.ReachyDevice={enabled:true};
  try{
    chatJob=null;asrJob=null;calls=[];
    await $('careCancel').onclick();
    assert(!calls.some(c=>c.path==='cancel'),'Leaving an idle interview keeps the safety worker running');
    assert(calls.some(c=>c.path==='stop-speech'&&c.body.preserve_safety),'Leaving setup keeps a spoken safety check-in playing');
  }finally{delete globalThis.ReachyDevice;}
  return {checks,passed:true};
  `;
  return await new Function('return (async()=>{'+setup+sources.conversation+'\n'+sources.care.replace('initializeCare();setInterval(pollCare,5000);','')+'\n'+tests+'})()')();
};
