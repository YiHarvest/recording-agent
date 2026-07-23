const $=s=>document.querySelector(s);
let records=[];
const session=localStorage.recordingSession||(localStorage.recordingSession=crypto.randomUUID());

const esc=s=>String(s??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const renderMD=s=>{
  if(typeof marked==='undefined')return esc(s);
  marked.setOptions({breaks:true,gfm:true});
  return marked.parse(String(s??''));
};

async function json(url,opt){
  const r=await fetch(url,opt);
  let data;
  try{data=await r.json()}catch{data={detail:'响应格式错误'}}
  if(!r.ok)throw new Error(typeof data.detail==='string'?data.detail:(data.detail?.message||`HTTP ${r.status}`));
  return data
}

function switchView(name){
  document.querySelectorAll('.view').forEach(v=>v.classList.toggle('hidden',!v.id.startsWith(name)));
  document.querySelectorAll('.nav-item').forEach(v=>v.classList.toggle('bg-white/10',v.dataset.view===name));
  history.replaceState(null,'',name==='assistant'?'#assistant':'#dashboard');
  if(name==='assistant')setTimeout(()=>$('#chat-input').focus(),100);
}
document.querySelectorAll('.nav-item').forEach(b=>{
  if(location.hash==='#assistant'||location.pathname==='/chat'){
    switchView('assistant');
  }
});

async function refresh(){
  const q=encodeURIComponent($('#search').value.trim());
  const [list,stats]=await Promise.all([json('/api/v1/recordings?search='+q),json('/api/v1/stats')]);
  records=list;

  const labels={all:'全部录音',pending:'等待处理',processing:'正在转写',completed:'沉淀完成',failed:'处理失败'};
  const colors={all:'bg-surface-200',pending:'bg-amber-50 border-l-warning',processing:'bg-brand-50 border-l-brand-500',completed:'bg-green-50 border-l-success',failed:'bg-red-50 border-l-danger'};

  $('#stats').innerHTML=Object.keys(labels).map(k=>`
    <div class="relative bg-white rounded-xl p-5 border border-surface-300 border-l-4 ${k==='completed'?'border-l-success':k==='failed'?'border-l-danger':k==='processing'?'border-l-brand-500':k==='pending'?'border-l-warning':''}">
      <span class="text-sm text-muted">${labels[k]}</span>
      <b class="block mt-3 text-2xl font-semibold">${stats[k]}</b>
    </div>
  `).join('');

  $('#empty').classList.toggle('hidden',records.length>0);

  const statusLabels={pending:'等待',processing:'处理中',completed:'已完成',failed:'失败'};
  const analysisLabels={not_started:'未开始',processing:'分析中',completed:'已完成',failed:'失败'};

  $('#rows').innerHTML=records.map(r=>`
    <tr class="border-b border-surface-200 hover:bg-brand-50/30 transition-colors">
      <td class="px-4 py-4">
        <div class="font-semibold">${esc(r.title||'等待生成标题')}</div>
        <div class="text-xs text-muted mt-1">#${r.id} · ${esc(r.original_filename)}</div>
      </td>
      <td class="px-4 py-4">
        <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold ${r.status==='completed'?'bg-green-100 text-success':r.status==='failed'?'bg-red-100 text-danger':r.status==='processing'?'bg-brand-100 text-brand-600':'bg-amber-100 text-warning'}">${statusLabels[r.status]}</span>
      </td>
      <td class="px-4 py-4">
        <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold ${r.analysis_status==='completed'?'bg-green-100 text-success':r.analysis_status==='failed'?'bg-red-100 text-danger':''}">${analysisLabels[r.analysis_status]||'—'}</span>
      </td>
      <td class="px-4 py-4 text-sm text-muted">${esc(r.language||'—')}</td>
      <td class="px-4 py-4 text-sm text-muted">${esc(String(r.created_at).replace('T',' ').slice(0,16))}</td>
      <td class="px-4 py-4 text-right space-x-2">
        <button onclick="showDetail(${r.id})" class="text-brand-500 hover:text-brand-600 text-sm font-medium focus:outline-none">查看</button>
        ${r.status==='completed'?`<a href="/api/v1/recordings/${r.id}/word" class="text-brand-500 hover:text-brand-600 text-sm font-medium">Word</a>`:''}
        ${r.status==='failed'?`<button onclick="retry(${r.id})" class="text-warning hover:text-amber-600 text-sm font-medium focus:outline-none">重试</button>`:''}
        ${r.analysis_status==='failed'?`<button onclick="retryAnalysis(${r.id})" class="text-warning hover:text-amber-600 text-sm font-medium focus:outline-none">重试分析</button>`:''}
      </td>
    </tr>
  `).join('');
}

window.showDetail=id=>{
  const r=records.find(x=>x.id===id);
  const d=$('#detail');
  d.querySelector('#detail-title').textContent=r.title||r.original_filename;
  d.querySelector('#detail-meta').innerHTML=`<span>#${r.id}</span><span>${esc(r.original_filename)}</span><span>${esc(r.language||'未知语言')}</span>`;
  d.querySelector('#detail-transcript').textContent=r.transcript||'暂无逐字稿';
  const e=d.querySelector('#detail-error');
  e.textContent=r.error||r.analysis_error||'';
  e.classList.toggle('hidden',!e.textContent);
  d.querySelector('#detail-audio').src=`/api/v1/recordings/${id}/audio`;
  d.showModal();
};

window.retry=async id=>{
  try{await json(`/api/v1/recordings/${id}/retry`,{method:'POST'});refresh()}catch(e){alert(e.message)}
};
window.retryAnalysis=async id=>{
  try{await json(`/api/v1/recordings/${id}/retry-analysis`,{method:'POST'});refresh()}catch(e){alert(e.message)}
};

async function upload(file){
  if(!file)return;
  const fd=new FormData;
  fd.append('file',file,file.name);
  $('#upload-msg').textContent='正在上传…';
  try{
    await json('/api/v1/upload',{method:'POST',body:fd});
    $('#upload-msg').textContent='上传成功';
    refresh()
  }catch(e){$('#upload-msg').textContent=e.message}
}

async function scan(){
  const x=await json('/api/v1/scan',{method:'POST'});
  alert(`发现 ${x.discovered} 个新录音`);
  refresh()
}

const drop=$('#drop');
['dragenter','dragover'].forEach(x=>drop.addEventListener(x,e=>{e.preventDefault();drop.classList.add('border-brand-500','bg-brand-50')}));
['dragleave','drop'].forEach(x=>drop.addEventListener(x,e=>{e.preventDefault();drop.classList.remove('border-brand-500','bg-brand-50')}));
drop.addEventListener('drop',e=>upload(e.dataTransfer.files[0]));

function addMessage(role,text,sources=[],confirmations=[]){
  const article=document.createElement('article');
  article.className=`flex gap-3 ${role==='user'?'justify-end':''}`;

  const avatar=role==='assistant'?`<div class="w-9 h-9 rounded-lg bg-ink-600 text-white flex items-center justify-center text-sm font-serif flex-shrink-0">拾</div>`:'';
  const links=sources.map(s=>`
    <a class="flex items-center justify-between gap-3 p-3 bg-white border border-surface-300 rounded-lg hover:border-brand-300 hover:bg-brand-50 transition-colors" href="/api/v1/recordings/${s.id}/word">
      <span>
        <b class="text-sm">#${s.id} ${esc(s.title||'录音')}</b>
        <span class="block text-xs text-muted mt-0.5">真实录音来源</span>
      </span>
      <b class="text-sm text-brand-500">下载 Word →</b>
    </a>
  `).join('');

  const bubbleClass=role==='user'?'bg-ink-600 text-white rounded-xl rounded-tr-sm':'bg-surface-50 rounded-xl rounded-tl-sm border border-surface-300';

  article.innerHTML=`
    ${avatar}
    <div class="${bubbleClass} p-4 max-w-[85%]">
      <div class="md-content">${renderMD(text)}</div>
      ${links?`<div class="space-y-2 mt-3">${links}</div>`:''}
    </div>
  `;

  $('#conversation').appendChild(article);

  for(const c of confirmations){
    const box=document.createElement('div');
    box.className='mt-3 p-3 bg-amber-50 border border-amber-200 rounded-lg';
    box.innerHTML=`<b class="text-sm">操作需要你的确认</b><br><span class="text-sm text-muted">${esc(c.message)}</span><br><button class="mt-2 px-3 py-1.5 bg-warning text-white rounded-lg text-sm font-medium hover:bg-amber-600 transition-colors focus:outline-none">确认执行</button>`;
    box.querySelector('button').onclick=async()=>{
      box.querySelector('button').disabled=true;
      try{
        await json('/api/v1/chat/confirm',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({session_id:session,token:c.confirmation_token})});
        addMessage('assistant','操作已确认并提交。');
      }catch(e){addMessage('assistant',e.message)}
    };
    article.querySelector('.md-content').parentElement.appendChild(box);
  }

  $('#conversation').scrollTop=$('#conversation').scrollHeight;
}

async function sendChat(message){
  if(!message.trim())return;
  addMessage('user',message);
  $('#chat-input').value='';
  $('#chat-input').style.height='auto';
  try{
    const x=await json('/api/v1/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({session_id:session,message})});
    addMessage('assistant',x.answer,x.sources,x.confirmations);
  }catch(e){addMessage('assistant',`请求失败：${e.message}`)}
}

window.sendChat=sendChat;

$('#chat-form').onsubmit=e=>{
  e.preventDefault();
  sendChat($('#chat-input').value);
};

refresh();
setInterval(()=>{if(!$('#assistant-view').classList.contains('hidden'))return;refresh()},5000);