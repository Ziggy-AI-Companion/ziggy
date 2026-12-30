'use strict';
(() => {
  let timer, running=false, loaded=false, search=0, refreshing=false;
  const status=$('libraryStatus'), progress=$('libraryProgress');
  const gb=bytes=>(bytes/1e9).toFixed(2)+' GB';
  const label=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el;};
  function row(parent,title,secondary) {
    const line=document.createElement('div');
    line.className='row';
    const text=label('span',title);
    if(secondary)text.append(label('small',secondary));
    line.append(text);parent.append(line);return line;
  }
  function button(line,caption,fn) {
    const b=label('button',caption);
    b.type='button';b.className='secondary';line.append(b);
    b.onclick=async()=>{
      b.disabled=true;
      try{await fn(b);}
      catch(e){status.textContent=e.message;}
      finally{b.disabled=running;}
    };
    return b;
  }
  async function install(body) {
    if(running)return;
    running=true;
    status.textContent='Checking the selected package…';
    try{await api('library/install',body);}
    catch(e){running=false;throw e;}
    await update();
  }
  function toolList(tools) {
    $('voicePackages').replaceChildren();
    for(const item of tools) {
      const line=row($('voicePackages'),item.label,item.size);
      if(item.installed)line.append(label('b','Installed'));
      else button(line,'Download',()=>install({kind:item.kind}));
    }
    for(const [id,kind,value] of [['recognizer','parakeet','parakeet'],['replyStyle','qwen_voice','expressive']]) {
      const control=$(id);
      const ready=tools.find(t=>t.kind===kind)?.installed;
      control.querySelector('option[value="'+value+'"]').disabled=!ready;
      if(!loaded&&ready&&localStorage.getItem('native-'+id)===value)control.value=value;
      control.onchange=()=>localStorage.setItem('native-'+id,control.value);
    }
    loaded=true;
  }
  async function update(){
    if(refreshing)return;
    refreshing=true;
    try {
      clearTimeout(timer);
      const s=await api('library');
      const finished=running&&s.status==='done';
      running=s.status==='running';
      if(!loaded||!running)toolList(s.tools);
      progress.hidden=!running;
      if(running) {
        progress.max=s.total||1;
        if(s.total)progress.value=s.received;else progress.removeAttribute('value');
        status.textContent='Downloading '+s.name+(s.total?' · '+Math.round(100*s.received/s.total)+'%':'…');
        timer=setTimeout(update,850);
      } else if(s.status==='failed') {
        status.textContent=s.detail;
      } else if(s.status==='done') {
        if(finished&&s.kind==='vision'){
          await refreshModels(true);
          $('matches').replaceChildren();
          $('modelResults').textContent='Added to your model list. Select it above and choose Load model setup to try it.';
        }
        status.textContent='Installed '+s.name+'. Your current session is unchanged.';
      }
      for(const b of document.querySelectorAll('#nativeLibrary button'))b.disabled=running;
    } catch(e) {
      status.textContent='Could not read download status. '+e.message;
      if(running)timer=setTimeout(update,2500);
    } finally {refreshing=false;}
  }
  $('modelSearch').onsubmit=async e=>{
    e.preventDefault();
    if(running)return;
    const current=++search, results=$('modelResults');
    $('matches').replaceChildren();results.textContent='Checking public model names…';
    try {
      const {matches}=await api('library/search',{query:$('modelQuery').value});
      if(current!==search)return;
      results.textContent=matches.length?matches.length+' results · newest first. Compatibility still needs a local trial.':'No matching public vision models.';
      for(const {repo,installed} of matches) {
        const line=row($('matches'),repo.replace('mlx-community/',''));
        if(installed){line.append(label('b','Installed'));continue;}
        button(line,'Check size',async b=>{
          const info=await api('library/check',{repo});
          if(current!==search)return;
          b.remove();
          line.querySelector('span').append(label('small',gb(info.size)+' · '+info.architecture+' · '+info.revision.slice(0,8)));
          button(line,'Download '+gb(info.size),()=>install({kind:'vision',repo,revision:info.revision,size:info.size}));
        });
      }
    } catch(error){results.textContent=error.message;}
  };
  $('nativeLibrary').addEventListener('toggle',()=>{if($('nativeLibrary').open)update();});
  update(); // Local inventory only. No online requests on page load.
})();
