import {expect,test} from '@playwright/test';
import {createServer,request} from 'node:http';
import type {AddressInfo} from 'node:net';
test('account, credential controls, incremental chat and RTL history',async({page})=>{
 let auth=false,key=false,verified=false,chat=false,completed=false;
 let finish=()=>{};
 const server=createServer(async(req,res)=>{
 const path=req.url!.split('?')[0];
 if(!path.startsWith('/api/')){const up=request({hostname:'127.0.0.1',port:3100,path:req.url,method:req.method,headers:req.headers},r=>{res.writeHead(r.statusCode!,r.headers);r.pipe(res)});req.pipe(up);return}
 let response:unknown={},status=200;
 if(path==='/api/accounts')status=201;
 else if(path==='/api/sessions'){auth=req.method==='POST';}
 else if(path==='/api/accounts/redeem'||path==='/api/accounts/request-code')response={ok:true};
 else if(!auth){status=401;response={detail:'login_required'}}
 else if(path==='/api/providers')response=[
 {id:'gemini',enabled:true,free_policy:'google_project_verification'},
 {id:'groq',enabled:true,free_policy:'billing_verification_unavailable'},
 {id:'cloudflare',enabled:true,free_policy:'billing_verification_unavailable'},
 {id:'openrouter',enabled:true,free_policy:'zero_price_variant'}];
 else if(path==='/api/credentials'){if(req.method==='POST')key=true;response=key?[{id:'k',provider:'openrouter',label:'Personal',available:true,billing_status:'zero_price_variant',last_verified:verified?1733000000:null}]:[];}
 else if(path.endsWith('/test'))response={models:['nvidia/nemotron-3.5-lightning:free'],verifiable_models:['nvidia/nemotron-3.5-lightning:free'],billing_status:'zero_price_variant'};
 else if(path.endsWith('/verify-model')){verified=true;response={id:'m'}}
 else if(path==='/api/models')response=verified?[{id:'m',remote_id:'nvidia/nemotron-3.5-lightning:free',pricing:'free'}]:[];
 else if(path==='/api/conversations'){if(req.method==='POST')chat=true;response=req.method==='POST'?{id:'c'}:chat?[{id:'c',title:'Hello'}]:[]}
 else if(path.endsWith('/messages')&&req.method==='POST'){
 res.writeHead(200,{'Content-Type':'text/event-stream'});res.write('event: delta\ndata: {"text":"First chunk"}\n\n');finish=()=>{completed=true;res.end('event: delta\ndata: {"text":" arrived"}\n\nevent: done\ndata: {"provider":"openrouter","model":"nvidia/nemotron-3.5-lightning:free","fallback_attempts":1}\n\n')};return;
 }else if(path.endsWith('/messages'))response=completed?[{id:'1',role:'user',content:'Hello',outcome:'ok'},{id:'2',role:'assistant',content:'First chunk arrived',outcome:'ok'}]:[];
 res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(response));
 });
 await new Promise<void>(r=>server.listen(0,'127.0.0.1',r));
 try{await page.setViewportSize({width:390,height:844});await page.goto('http://127.0.0.1:'+(server.address() as AddressInfo).port);
 await page.getByRole('button',{name:'Create an account'}).click();await page.getByLabel('Email',{exact:true}).fill('user@example.invalid');await page.getByLabel('Password (12 characters minimum)').fill('test-password-example');
 await page.getByRole('button',{name:'Register',exact:true}).click();await expect(page.getByRole('status').last()).toContainText('Check your email');
 await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await page.getByRole('button',{name:'Open menu'}).click();
 await page.getByRole('button',{name:'Keys & account'}).click();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 const providerLinks:Record<string,string>={
  gemini:'https://aistudio.google.com/app/apikey',
  groq:'https://console.groq.com/keys',
  cloudflare:'https://dash.cloudflare.com/profile/api-tokens',
  openrouter:'https://openrouter.ai/settings/keys',
 };
 await expect(page.locator('#provider-select')).toHaveValue('openrouter');
 for(const [provider,url] of Object.entries(providerLinks)){
  await page.locator('#provider-select').selectOption(provider);
  const link=page.getByRole('link',{name:'Get API Key'});
  await expect(link).toHaveAttribute('href',url);
  await expect(link).toHaveAttribute('target','_blank');
  await expect(link).toHaveAttribute('rel','noopener noreferrer');
 }
 await page.locator('#provider-select').selectOption('groq');
 await expect(page.getByText(/Catalog only/)).toBeVisible();
 await page.locator('#provider-select').selectOption('openrouter');
 await page.getByLabel('Label',{exact:true}).fill('Personal');await page.getByLabel(/New API key/).fill('synthetic');await page.getByRole('button',{name:'Save key'}).click();
 await page.getByRole('button',{name:'Test',exact:true}).click();await page.getByRole('button',{name:/Verify model ·/}).click();await page.getByRole('button',{name:'Back to chat'}).click();
 await page.getByLabel('Message',{exact:true}).fill('Hello');await page.getByLabel('Message',{exact:true}).press('Enter');await expect(page.locator('.partial')).toHaveText('First chunk');finish();
 await expect(page.getByText(/fallback attempts: 1/)).toBeVisible();
 await expect(page.getByRole('button',{name:'Copy',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Open menu'}).click();await page.getByRole('button',{name:'New conversation'}).click();
 await page.getByRole('button',{name:'Open menu'}).click();await page.getByRole('navigation').getByRole('button',{name:'Hello'}).click();await expect(page.locator('.bubble.assistant')).toContainText('First chunk arrived');
 await page.getByRole('button',{name:'Open menu'}).click();await page.getByRole('button',{name:'Change theme'}).click();await expect(page.locator('main.nova')).toHaveClass(/dark/);
 await page.getByRole('button',{name:'العربية'}).click();await expect(page.locator('html')).toHaveAttribute('dir','rtl');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.getByRole('button',{name:'المفاتيح والحساب'}).click();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 }finally{server.closeAllConnections();server.close()}
});
