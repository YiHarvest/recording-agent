const conv=document.querySelector('#conversation'),input=document.querySelector('#chat-input');
const form=document.querySelector('#chat-form'),sendButton=document.querySelector('#send-button');
const session=localStorage.recordingSession||(localStorage.recordingSession=crypto.randomUUID());
let sending=false;

const esc=s=>String(s??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const renderMD=s=>{
  if(typeof marked==='undefined')return esc(s);
  marked.setOptions({breaks:true,gfm:true});
  const html=marked.parse(String(s??''));
  return typeof DOMPurify==='undefined'?esc(s):DOMPurify.sanitize(html);
};

function add(role,text){
  const d=document.createElement('div');
  d.className=`max-w-[85%] p-4 rounded-xl text-sm leading-relaxed ${role==='user'?'ml-auto bg-ink-600 text-white rounded-tr-sm':'bg-surface-50 border border-surface-300 rounded-tl-sm'}`;
  d.innerHTML=role==='user'
    ?`<div class="whitespace-pre-wrap">${esc(text)}</div>`
    :`<div class="md-content">${renderMD(text)}</div>`;
  conv.appendChild(d);
  conv.scrollTop=conv.scrollHeight;
}

async function confirm(token){
  try{
    const r=await fetch('/api/v1/chat/confirm',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({session_id:session,token})});
    const x=await r.json();
    if(!r.ok)throw Error(x.detail);
    add('assistant','操作已确认并提交。');
  }catch(e){add('assistant',e.message)}
}

async function send(){
  const m=input.value.trim();
  if(!m||sending)return;
  sending=true;
  sendButton.disabled=true;
  add('user',m);
  input.value='';
  try{
    const r=await fetch('/api/v1/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({session_id:session,message:m})});
    const x=await r.json();
    if(!r.ok)throw Error(x.detail||'请求失败');
    add('assistant',x.answer);
    for(const c of x.confirmations||[]){
      const b=document.createElement('button');
      b.className='mt-2 px-3 py-1.5 bg-warning text-white rounded-lg text-sm font-medium hover:bg-amber-600 transition-colors focus:outline-none';
      b.textContent='确认执行';
      b.onclick=()=>{b.disabled=true;confirm(c.confirmation_token)};
      conv.lastElementChild.querySelector('.md-content').appendChild(b);
    }
  }catch(e){add('assistant',e.message)}
  finally{
    sending=false;
    sendButton.disabled=false;
    input.focus();
  }
}

form.addEventListener('submit',event=>{
  event.preventDefault();
  send();
});

input.addEventListener('keydown',event=>{
  if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){
    event.preventDefault();
    form.requestSubmit();
  }
});
