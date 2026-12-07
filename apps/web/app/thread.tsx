"use client";
import { providerStatus } from "./provider-status";
import {useEffect,useRef,useState} from "react";
import Markdown from "react-markdown";
import highlight from "rehype-highlight";
import {api} from "../../../packages/api-client";

type Credential={id:string;provider:string;label:string};
type Conversation={id:string;title:string};
type Model={id:string;remote_id:string;pricing:string};
type Message={id:string;role:string;content:string;outcome?:string;provider?:string|null;model?:string|null};
type Props={credentials:Credential[];ar:boolean;settings:()=>void};

async function all<T>(path:string,signal?:AbortSignal):Promise<T[]> {
  const items:T[]=[];
  for(let offset=0;;offset+=100){
    const r=await fetch("/api/"+path+"?limit=100&offset="+offset,{signal,cache:"no-store"});
    if(!r.ok)throw Error("history_unavailable");
    const page:T[]=await r.json();items.push(...page);
    if(page.length<100)return items;
  }
}

export default function Thread({credentials,ar,settings}:Props){
 const t=(en:string,arabic:string)=>ar?arabic:en;
 const [chats,setChats]=useState<Conversation[]>([]),[id,setId]=useState(""),[messages,setMessages]=useState<Message[]>([]);
 const [routing,setRouting]=useState<"auto"|"manual">("auto");
 const [credential,setCredential]=useState(credentials[0]?.id??""),[models,setModels]=useState<Model[]>([]),[model,setModel]=useState("");
 const [draft,setDraft]=useState(""),[retry,setRetry]=useState(""),[live,setLive]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState(""),[routeInfo,setRouteInfo]=useState("");
 const abort=useRef<AbortController|null>(null),scroll=useRef<HTMLDivElement>(null);
 useEffect(()=>()=>abort.current?.abort(),[]);
 useEffect(()=>{const c=new AbortController();all<Conversation>("conversations",c.signal).then(setChats).catch(()=>{});return ()=>c.abort()},[]);
 useEffect(()=>{
   let current=true;setModels([]);setModel("");
   if(routing==="manual"&&credential)api<Model[]>("models?credential_id="+encodeURIComponent(credential)).then(list=>{if(current){setModels(list);setModel(list[0]?.id??"")}}).catch(()=>{});
   return ()=>{current=false};
 },[credential,routing]);
 useEffect(()=>{const c=new AbortController();setMessages([]);setRetry("");setError("");
   function refresh(){if(id&&!abort.current)all<Message>("conversations/"+id+"/messages",c.signal).then(setMessages).catch(()=>{})}
   refresh();window.addEventListener("focus",refresh);return ()=>{c.abort();window.removeEventListener("focus",refresh)}},[id]);
 useEffect(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight},[live,messages]);
 async function send(content:string){
   if(!content.trim()||abort.current||(routing==="manual"&&!model))return;
   const controller=new AbortController();abort.current=controller;setBusy(true);setError("");setRetry("");setLive("");setRouteInfo("");
   let chat=id;
   try{
     if(!chat){const title=content.trim().slice(0,80);chat=(await api<{id:string}>("conversations","POST",{title})).id;setChats(v=>[{id:chat,title},...v]);setId(chat)}
     setDraft("");setMessages(v=>[...v,{id:crypto.randomUUID(),role:"user",content}]);
     const body:Record<string,unknown>={content,routing_mode:routing,request_id:crypto.randomUUID()};
     if(routing==="manual"){body.credential_id=credential;body.model_id=model;}
     const r=await fetch("/api/conversations/"+chat+"/messages?stream=true",{method:"POST",signal:controller.signal,headers:{"Content-Type":"application/json","X-Nova-Request":"1"},body:JSON.stringify(body)});
     if(!r.ok)throw Error((await r.json()).detail??"request_failed");
     if(!r.body)throw Error("stream_unavailable");
     const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();let buf="",done=false;
     for(;;){
       const item=await reader.read();if(item.done)break;buf+=item.value;let pos;
       while((pos=buf.indexOf("\n\n"))>=0){
         const frame=buf.slice(0,pos);buf=buf.slice(pos+2);const lines=frame.split("\n");
         const event=lines[0].slice(7);const value=JSON.parse(lines[1].slice(6));
         if(event==="delta")setLive(v=>v+value.text);
         if(event==="error")throw Error(value.detail);
         if(event==="done"){
           done=true;
           if(value.provider)setRouteInfo(t("Answered by ","أجاب بواسطة ")+value.provider+" · "+value.model+(value.fallback_attempts? t(" · fallback attempts: "," · محاولات التبديل: ")+value.fallback_attempts:""));
         }
       }
     }
     if(!done)throw Error("incomplete_stream");
   }catch(e){setError(controller.signal.aborted?t("Stopped","تم الإيقاف"):e instanceof Error?e.message:"request_failed");setRetry(content)}
   finally{try{if(chat)setMessages(await all<Message>("conversations/"+chat+"/messages"))}catch{setError("history_unavailable")}abort.current=null;setLive("");setBusy(false)}
 }
 async function remove(){if(!confirm(t("Delete this conversation?","حذف هذه المحادثة؟")))return;try{await api("conversations/"+id,"DELETE");setChats(v=>v.filter(c=>c.id!==id));setId("")}catch{setError("delete_failed")}}
 return <div className="studio"><aside><button disabled={busy} onClick={()=>{setId("");setMessages([]);setDraft("")}}>＋ {t("New conversation","محادثة جديدة")}</button><h2>{t("History","السجل")}</h2><nav>{chats.map(c=><button key={c.id} aria-current={id===c.id} disabled={busy} onClick={()=>setId(c.id)}>{c.title}</button>)}</nav><button disabled={busy} onClick={settings}>{t("Keys & account","المفاتيح والحساب")}</button></aside>
 <article>
 <div className="toolbar">
 <label>{t("Routing","التوجيه")}<select disabled={busy} value={routing} onChange={e=>setRouting(e.target.value as "auto"|"manual")}><option value="auto">{t("Automatic free failover","تبديل مجاني تلقائي")}</option><option value="manual">{t("Choose a free model","اختيار نموذج مجاني")}</option></select></label>
 {routing==="manual"&&<>
 <label>{t("Credential","المفتاح")}<select disabled={busy} value={credential} onChange={e=>setCredential(e.target.value)}>{credentials.map(k=><option key={k.id} value={k.id}>{k.provider} · {k.label}</option>)}</select></label>
 <label>{t("Model","النموذج")}<select disabled={busy} value={model} onChange={e=>setModel(e.target.value)}>{models.map(m=><option key={m.id} value={m.id}>{m.remote_id} · {m.pricing}</option>)}</select></label>
 </>}
 {id&&<button disabled={busy} onClick={()=>void remove()}>{t("Delete","حذف")}</button>}
 </div>
 {routing==="auto"&&<p className="provider-help">{t("NOVA chooses only verified free models from your own provider keys. It switches after a quota error, up to three attempts.","تختار NOVA النماذج المجانية المتحقّق منها باستخدام مفاتيحك. تنتقل تلقائياً عند نفاد الحصة، حتى ثلاث محاولات.")}</p>}
 <div className="transcript" ref={scroll}>{!messages.length&&!live&&<h1>{id?chats.find(c=>c.id===id)?.title:t("Start a conversation","ابدأ محادثة")}</h1>}
 {messages.map(m=><div key={m.id} className={"bubble "+m.role}><b>{m.role==="user"?t("You","أنت"):"NOVA"}</b>{m.outcome&&m.outcome!=="ok"&&<small> · {m.outcome}</small>}{m.provider&&<small> · {m.provider} / {m.model}</small>}<Markdown skipHtml rehypePlugins={[highlight]} components={{img:()=>null}}>{m.content}</Markdown>{m.role==="assistant"&&<button onClick={()=>navigator.clipboard.writeText(m.content).catch(()=>setError("clipboard_unavailable"))}>{t("Copy","نسخ")}</button>}</div>)}
 {busy&&<div className="bubble assistant"><b>NOVA</b><div className="partial">{live||"…"}</div></div>}</div>
 {routing==="manual"&&!model&&<button disabled={busy} onClick={settings}>{t("Verify a free provider model to chat","تحقق من نموذج مجاني لبدء المحادثة")}</button>}
 <form className="composer" onSubmit={e=>{e.preventDefault();void send(draft)}}><textarea aria-label={t("Message","الرسالة")} value={draft} maxLength={12000} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send(draft)}}} placeholder={t("Write a message…","اكتب رسالة…")}/>{busy?<button type="button" onClick={()=>abort.current?.abort()}>{t("Stop","إيقاف")}</button>:<button disabled={(routing==="manual"&&!model)||!draft.trim()}>{t("Send","إرسال")}</button>}</form>
 <div role="status">{routeInfo} {providerStatus(error, ar)} {retry&&!busy&&<button onClick={()=>void send(retry)}>{t("Retry as a new turn","إعادة المحاولة كطلب جديد")}</button>}</div></article></div>
}
