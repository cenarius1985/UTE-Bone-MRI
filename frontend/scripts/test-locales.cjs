// Browser smoke tests for all leaf pages. Use isolated browser storage and block all network access.
const {chromium}=require('playwright'), esbuild=require('esbuild'), assert=require('node:assert/strict'), fs=require('fs'),path=require('path');
process.chdir(path.resolve(__dirname,'..'));
(async()=>{
const pages=fs.readdirSync('src/app',{recursive:true}).map(p=>p.replaceAll('\\','/')).filter(p=>p.endsWith('/page.tsx')&&p!=='admin/page.tsx').sort();
const code=pages.map((p,i)=>"import Page"+i+" from './src/app/"+p+"';").join('\n')+
`import React from 'react'; import {createRoot} from 'react-dom/client';import {Language} from './src/components/Language';
const P=[${pages.map((_,i)=>'Page'+i)}][Number(location.hash.slice(1))];
createRoot(document.getElementById('root')).render(<><div id="switch"><Language/></div><main id="test-page"><P/></main></>);`;
const built=await esbuild.build({stdin:{contents:code,resolveDir:process.cwd(),loader:'tsx'},define:{'process.env.NODE_ENV':'"production"','process.env':'{}'},bundle:true,write:false,jsx:'automatic',loader:{'.svg':'empty','.css':'empty','.png':'empty','.jpg':'empty','.webp':'empty'},logLimit:4,plugins:[{name:'fixtures',setup(build){
 build.onResolve({filter:/^(\/public\/|next\/|utils\/parseClient|components\/auth\/AdminGuard|parse$|react-plotly|plotly\.js|react-apexcharts|apexcharts)/},a=>({path:a.path,namespace:'fixture'}))
 build.onLoad({filter:/.*/,namespace:'fixture'},a=>({contents:a.path.includes('parse')?`const u={id:'fixture',get:k=>k==='role'?'admin':'fixture',getUsername:()=>'fixture',getSessionToken:()=>'',toJSON:()=>({}),fetch:async()=>u};
 export default {User:{current:()=>u},Cloud:{run:async()=>[]},Query:class{find(){return Promise.resolve([])}},Object:{extend:()=>class{}},initialize(){}};export const initParse=()=>{},forceLogoutInvalidSession=()=>{};`:`const router={push(){},replace(){},prefetch(){},back(){}}; export const useRouter=()=>router,useParams=()=>({analysisId:'fixture',jobId:'fixture',thkId:'fixture'}),usePathname=()=>location.pathname,useSearchParams=()=>new URLSearchParams(),redirect=()=>{};
export default ${a.path==='next/dynamic'?'()=>()=>null':'({children})=>children||null'};`}))
}}]});
const b=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'msedge',headless:true});let fails=0;
try{
for(const [i,file] of pages.entries()){
 const p=await b.newPage();p.setDefaultTimeout(3500);const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',r=> r.request().isNavigationRequest()?r.fulfill({contentType:'text/html',body:'<html><body><div id="root"></div></body></html>'}):r.fulfill({status:503,contentType:'application/json',body:'{}'}));
 try{
 await p.goto('http://localhost:5770/'+file.replace('/page.tsx','')+'#'+i);
 await p.addScriptTag({content:built.outputFiles[0].text});
 const sel=p.locator('#switch select');await sel.waitFor();await p.waitForTimeout(240);
 const main=p.locator('#test-page');
 const guide=main.locator('button').filter({hasText:/ver guía|view guide|see guide|show guide|documentación de uso|usage documentation|user guide/i}).first();
 if(await guide.isVisible())await guide.click();
 const states=[];
 const parameters = () => main.evaluate(el=>Array.from(el.querySelectorAll('input[type=number],input[type=checkbox],input[type=range],input[type=radio]'),e=>[e.type,e.value,e.checked]));
 const initial = await parameters();
 for(const lang of ['en','es','en']){
  await sel.selectOption(lang);await p.waitForTimeout(90);
  assert.equal(await p.locator('html').getAttribute('lang'),lang);
  assert.equal(await p.evaluate(()=>localStorage.getItem('ute-bone-locale')),lang);
  assert.deepEqual(await parameters(),initial);
  states.push(await main.evaluate(el=>el.innerText+'\n'+[...el.querySelectorAll('[title],[placeholder],[aria-label]')].map(x=>x.title||x.placeholder||x.getAttribute('aria-label')).join('\n')));
 }
 if(process.env.REVIEW_DIR)fs.writeFileSync(path.join(process.env.REVIEW_DIR,'screen'+i+'.json'),JSON.stringify(states));
 assert(states[0].trim().length>0,'empty page');assert(states[0]!==states[1],'unchanged: '+states[0].slice(0,90));assert(states[1]!==states[2],'did not switch back');
 assert.equal(states[2].split('\n')[0],states[0].split('\n')[0]);
 assert(!errors.length,errors.join(',').slice(0,220));
 console.log('OK',i,file,states[0].length)
 }catch(e){console.error('FAIL',i,file,e.message.slice(0,150),errors.slice(0,2));fails++}finally{await p.close()}
}
}finally{await b.close()}
if(fails)process.exitCode=1;
})().catch(e=>{console.error(e.message.slice(0,700));process.exitCode=1})
