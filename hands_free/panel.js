'use strict';
const el = id => document.getElementById(id);
const info = {
  starting:['Starting Ziggy','Opening the private browser session.'],
  loading:['Loading Gemma','Preparing local vision and conversation.'],
  connecting:['Waiting for Reachy','Check power and Ethernet. Keep the space around the head clear.'],
  paused:['Ziggy is paused','Choose Resume to wake Reachy.'],
  stopping:['Stopping the session','Waiting for the camera and microphone to close.'],
  ready:['Ziggy is ready','Ask “What is two plus three?” No wake word is needed.'],
  review:['Waiting for a current safety review','Video coverage is unconfirmed.'],
  camera:['Waiting for fresh video','Check Reachy’s power and Ethernet cable.'],
  microphone:['Waiting for microphone audio','Ziggy will retry the microphone connection.'],
  speech:['Waiting for speech recognition','Video can run while the local speech recognizer is unavailable.'],
  speaker:['Check the speaker','A spoken check-in could not be delivered.'],
  model_error:['Gemma failed to load','Retrying. Check the installed local models if this continues.'],
  retry:['Reconnecting','Check Ethernet, Reachy power, Local Network access and other robot apps. Ziggy will retry.'],
  offline:['Cannot reach Ziggy','The service may be restarting. Monitoring is unconfirmed.']
};
async function api(path, body) {
  const options = body ? {method:'POST',headers:{'Content-Type':'application/json','X-Ziggy-Control':'local'},body:JSON.stringify(body)} : {};
  const r = await fetch('/api/'+path,{...options,signal:AbortSignal.timeout(4500)});
  if (!r.ok) throw Error('Unable to complete the request. Check the settings and try again.');
  return r.json();
}
let paused=false, profile, busy=false;
function render(s) {
  const [title,detail] = info[s.state] || info.offline;
  el('state').textContent = title;
  el('state').className = s.state==='ready' ? 'good':'';
  el('detail').textContent = s.state==='ready' && !s.device.listen ? 'Audio conversation is off. Check your listening preferences or pause and resume Ziggy.' : detail;
  el('model').textContent = s.model?'Gemma 4 12B loaded':'Unconfirmed';
  el('video').textContent = s.device.video?'Live frames':'No verified feed';
  el('mic').textContent = s.device.audio?'Receiving audio':'No verified audio';
  el('review').textContent = (s.review || 'Unconfirmed')+(s.age==null?'':' · '+s.age+' s ago');
  el('reminder').textContent = s.state==='offline' ? 'Unconfirmed' :
    ({dismissed:'Acknowledged',shown:'Issued · no acknowledgment'})[s.reminder] || 'None yet';
  const active=['alert','checking'].includes(s.alert);
  el('incident').textContent = ({checking:'Check-in open. Reply “I’m okay” or “I need help.”',alert:'Local alert raised. Nobody was called.',resolved:'Check-in closed.'})[s.alert] || (s.state==='offline'?'Unknown':'No open check-in.');
  el('ack').hidden = s.alert!=='alert';
  el('simulate').disabled = busy || active || s.paused || !s.device.video;
  paused = s.paused;
  el('toggle').textContent = paused?'Resume Ziggy':'Pause Ziggy';
  el('toggle').disabled = busy || s.state==='offline' || s.state==='stopping';
}
async function refresh() {
  try { render(await api('hands-free')); }
  catch { render({state:'offline',device:{}}); }
}
async function poll(){await refresh();setTimeout(poll,2000);}
async function act(fn) {
  if (busy) return;
  busy=true; el('error').textContent='';
  try { await fn(); } catch(e) { el('error').textContent=e.message; }
  finally { busy=false; await refresh(); }
}
el('toggle').onclick=()=>act(()=>api('hands-free/'+(paused?'resume':'pause'),{}));
el('simulate').onclick=()=>act(()=>api('safety/simulate',{}));
el('ack').onclick=()=>act(async()=>{
  const i=(await api('safety')).incident;
  if(i?.state==='alert') await api('safety/action',{incident_id:i.id,action:'acknowledge'});
});
el('schedule').ontoggle=async()=>{
  if(!el('schedule').open || profile) return;
  await act(async()=>{
    profile=(await api('care')).profile;
    for (const k of ['name','location']) el(k).value=profile[k];
    el('zone').value=profile.time_zone;
    el('language').value=profile.reminder_locale;
    el('reminders').value=profile.reminders.map(r=>r.label+' | '+r.at).join('\n');
    el('save').disabled=false;
    el('fields').disabled=false;
  });
};
el('profile').onsubmit=e=>{
  e.preventDefault();
  el('saved').textContent='';
  act(async()=>{
    const reminders=el('reminders').value.split('\n').filter(l=>l.trim()).map(line=>{
      const m=line.trim().match(/^(.+?)\s*\|\s*((?:[01]\d|2[0-3]):[0-5]\d)$/);
      if(!m) throw Error('Use a label followed by | and a 24-hour time, for example Test chime | 17:30.');
      return {label:m[1].trim(),at:m[2]};
    });
    profile=(await api('care/save',{confirmed:true,profile:{...profile,reminders,
      name:el('name').value.trim(),location:el('location').value.trim(),
      time_zone:el('zone').value.trim(),reminder_locale:el('language').value}})).profile;
    el('saved').textContent='Saved on this Mac.';
  });
};
poll();
