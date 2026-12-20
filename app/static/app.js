const $ = id => document.getElementById(id);
const names = [
  ["chatgpt","ChatGPT"],["gemini","Gemini"],["doubao","豆包"],
  ["deepseek","DeepSeek"],["claude","Claude"],["glm","智谱 GLM"],
  ["kimi","Kimi"],["qwen","通义千问"]
];
let token = sessionStorage.getItem("ai_token") || "";
let providerInfo = [];
let lastAnswers = [];

async function api(path, options={}) {
  const headers = {...(options.headers||{})};
  if(token) headers.Authorization = `Bearer ${token}`;
  if(options.body) headers["Content-Type"]="application/json";
  const res = await fetch(path,{...options,headers});
  const data = await res.json().catch(()=>({detail:"服务器返回了无法识别的内容"}));
  if(!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}
function showLogin(){ $("loginView").classList.remove("hidden"); $("appView").classList.add("hidden"); }
function showApp(){ $("loginView").classList.add("hidden"); $("appView").classList.remove("hidden"); }
async function loadProviders(){
  const data=await api("/api/providers");
  providerInfo=data.providers;
  $("providerList").innerHTML="";
  providerInfo.forEach(p=>{
    const row=document.createElement("label");
    row.className="provider"+(!p.configured?" unconfigured":"");
    const cb=document.createElement("input");cb.type="checkbox";cb.value=p.id;cb.checked=p.configured;
    cb.disabled=!p.configured;
    cb.addEventListener("change",updateCount);
    const title=document.createElement("span");title.textContent=p.name;
    const status=document.createElement("span");status.className="status";status.textContent=p.configured?"已配置":"未配置";
    row.append(cb,title,status);$("providerList").append(row);
  });
  updateCount();
}
function updateCount(){
 const count=[...document.querySelectorAll(".provider input:checked")].length;
 $("selectedCount").textContent=`已选择 ${count} 个模型`;
}
$("loginForm").addEventListener("submit",async e=>{
 e.preventDefault();$("loginError").textContent="";
 try{const data=await api("/api/login",{method:"POST",body:JSON.stringify({password:$("password").value})});
 token=data.token;sessionStorage.setItem("ai_token",token);await loadProviders();showApp();}
 catch(err){$("loginError").textContent=err.message;}
});
$("logoutBtn").addEventListener("click",()=>{token="";sessionStorage.removeItem("ai_token");showLogin();});
function cardShell(p){
 const card=document.createElement("article");card.className="answer-card";
 const top=document.createElement("div");top.className="answer-top";
 const title=document.createElement("b");title.textContent=p.name;
 const meta=document.createElement("span");meta.className="answer-meta status-wait";meta.textContent="正在等待…";
 top.append(title,meta);
 const body=document.createElement("div");body.className="answer-body";body.textContent="正在请求模型…";
 const actions=document.createElement("div");actions.className="answer-actions";
 const copy=document.createElement("button");copy.className="secondary";copy.textContent="复制答案";copy.disabled=true;
 copy.addEventListener("click",()=>navigator.clipboard.writeText(body.textContent));
 actions.append(copy);card.append(top,body,actions);
 return {card,meta,body,copy};
}
$("askBtn").addEventListener("click",async()=>{
 const message=$("prompt").value.trim();
 if(!message){$("prompt").focus();return;}
 const selected=[...document.querySelectorAll(".provider input:checked")].map(x=>x.value);
 if(!selected.length){alert("请至少选择一个已配置的 AI 模型。");return;}
 $("askBtn").disabled=true;$("askBtn").textContent="正在并行请求…";
 $("results").innerHTML="";lastAnswers=[];
 const shells={};
 selected.forEach(id=>{const p=providerInfo.find(x=>x.id===id);shells[id]=cardShell(p);$("results").append(shells[id].card);});
 $("copyAllBtn").disabled=true;
 try{
  const data=await api("/api/chat",{method:"POST",body:JSON.stringify({
   message,system_prompt:$("systemPrompt").value,providers:selected
  })});
  data.results.forEach(r=>{
   const s=shells[r.id];
   if(r.status==="success"){
    s.body.textContent=r.answer;s.meta.textContent=`成功 · ${r.seconds??"-"} 秒 · ${r.model||""}`;
    s.meta.className="answer-meta status-ok";s.copy.disabled=false;
    lastAnswers.push(`${r.name}\n${r.answer}`);
   }else{
    s.body.textContent=r.error||"请求失败";s.meta.textContent=r.status==="not_configured"?"未配置":"失败";
    s.meta.className="answer-meta status-error";
   }
  });
  $("copyAllBtn").disabled=!lastAnswers.length;
 }catch(err){Object.values(shells).forEach(s=>{s.body.textContent=err.message;s.meta.textContent="请求失败";s.meta.className="answer-meta status-error";});}
 finally{$("askBtn").disabled=false;$("askBtn").textContent="✦ 同时询问 AI";}
});
$("copyAllBtn").addEventListener("click",()=>navigator.clipboard.writeText(lastAnswers.join("\n\n--------------------\n\n")));
(async()=>{
 if(token){try{await loadProviders();showApp();}catch(e){sessionStorage.removeItem("ai_token");token="";showLogin();}}
 else showLogin();
})();
