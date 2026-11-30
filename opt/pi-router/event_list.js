(() => {
  const list=document.getElementById('events'), category=document.getElementById('category');
  const more=document.getElementById('more');
  let limit=40, previous=null;
  function filter(){
    if (!category) return;
    let count=0;
    for(const row of list.children){
      const match=!category.value || category.value===row.querySelector('.log-source').textContent;
      if(match)count++;
      row.hidden=!match || count>limit;
    }
    more.hidden=count<=limit;document.getElementById('no-events').hidden=count>0;
  }
  function render(rows){
    const fragment=document.createDocumentFragment();
    for(const [iso,display,source,message] of rows){
      const li=document.createElement('li');li.className='log-row';
      const when=document.createElement('time');when.dateTime=iso;when.textContent=display;
      const kind=document.createElement('span');kind.className='log-source';kind.textContent=source;
      const msg=document.createElement('span');msg.textContent=message;
      li.append(when,kind,msg);fragment.append(li);
    }
    if(!rows.length && !category){const li=document.createElement('li');li.textContent='Событий пока нет.';fragment.append(li);}
    list.replaceChildren(fragment);
    if(category){
      const selected=category.value, sources=[...new Set(rows.map(r=>r[2]))].sort((a,b)=>a.localeCompare(b,'ru'));
      category.replaceChildren(new Option('Все',''),...sources.map(s=>new Option(s,s)));
      category.value=sources.includes(selected)?selected:'';
      filter();
    }
  }
  if(category){category.onchange=()=>{limit=40;filter();};more.onclick=()=>{limit+=40;filter();};filter();}
  async function refresh(){
    try{
      if(!document.hidden){
        const res=await fetch('/api/device/events'+(category?'':'?recent=1'),{cache:'no-store'});
        if(res.ok){
          const rows=await res.json(), signature=JSON.stringify(rows);
          if(signature!==previous){render(rows);previous=signature;}
        }
      }
    }catch{/* Keep the last available journal entries while reconnecting. */}
    setTimeout(refresh,15000);
  }
  setTimeout(refresh,15000);
})();
