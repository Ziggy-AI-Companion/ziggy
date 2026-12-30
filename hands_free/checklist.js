'use strict';
const checks = [...document.querySelectorAll('.step')];
const key = 'ziggy.home.checks.v1';
let scores = [];
try { scores = JSON.parse(localStorage.getItem(key)) || []; } catch {}
if (!Array.isArray(scores)) scores=[];
function update() {
  const values = checks.map(step => step.querySelector('select').value);
  const done = values.filter(Boolean).length;
  document.getElementById('meter').value=done;
  document.getElementById('score').textContent=done+' of 10 checked · '+values.filter(v=>v==='pass').length+' passed · '+values.filter(v=>v==='retry').length+' to retry';
  checks.forEach((s,i)=>s.dataset.result=values[i]);
  try { localStorage.setItem(key,JSON.stringify(values)); } catch {}
}
checks.forEach((step,i)=>{
  const line=document.createElement('div'),label=document.createElement('label'),select=document.createElement('select');
  line.className='actions';select.id='step-'+i;label.htmlFor=select.id;
  label.textContent='Result for check '+(i+1);
  for (const [value,text] of [['','To test'],['pass','Passed'],['retry','Needs another look']]) select.add(new Option(text,value));
  select.value=['pass','retry'].includes(scores[i])?scores[i]:'';
  select.onchange=update;line.append(label,select);step.append(line);
});
document.getElementById('clear').onclick=()=>{
  if(!confirm('Clear all ten results on this browser?'))return;
  for (const s of checks) s.querySelector('select').value='';
  update();
};
function openSetup(){if(location.hash==='#setup')document.getElementById('setup').open=true;}
window.addEventListener('hashchange',openSetup);openSetup();
document.getElementById('print').onclick=()=>window.print();
document.getElementById('letter').onclick=()=>document.getElementById('notice').showModal();
update();
