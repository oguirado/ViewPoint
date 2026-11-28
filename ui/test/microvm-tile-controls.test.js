import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {parse,compileScript,compileTemplate} from '@vue/compiler-sfc';
import {createSSRApp} from 'vue';
import {renderToString} from '@vue/server-renderer';
import {assertAnchoredControls, collectAgentControls} from '../src/agent/agentLane.js';
import {collectQaAnchors} from '../src/qa/anchorCollector.js';
const require=createRequire(import.meta.url),source=readFileSync(new URL('../src/components/GuestCommandPanel.vue',import.meta.url),'utf8'),d=parse(source).descriptor;
const replacements=[['vue',pathToFileURL(require.resolve('vue')).href],['vue/server-renderer',pathToFileURL(require.resolve('vue/server-renderer')).href],['../../electron/guestCommandValues.js',new URL('../electron/guestCommandValues.js',import.meta.url).href],['../wall/rewindStateControls.js',new URL('../src/wall/rewindStateControls.js',import.meta.url).href],['../wall/restoreDuration.js',new URL('../src/wall/restoreDuration.js',import.meta.url).href]];
function imports(s){for(const [a,b] of replacements)for(const quote of ["'",'"'])s=s.replaceAll(`from ${quote}${a}${quote}`,`from '${b}'`);return s;}
const script=compileScript(d,{id:'microvm-controls'}),C=(await import('data:text/javascript;base64,'+Buffer.from(imports(script.content)).toString('base64'))).default;
const t=compileTemplate({source:d.template.content,filename:'GuestCommandPanel.vue',id:'microvm-controls',ssr:true,ssrCssVars:d.cssVars,compilerOptions:{bindingMetadata:script.bindings}});assert.deepEqual(t.errors,[]);
const {ssrRender}=await import('data:text/javascript;base64,'+Buffer.from(imports(t.code)).toString('base64'));
const session={schema:'guest_command_session/v0.2',workload_id:'workload-test',generation:1,owner_id:'actor-test',profile_id:'guest-command-arm64-v1',backend:'firecracker',isa:'aarch64',phase:'ready',ownership:'held',jobs_started:0,job:null,controls:{cancel:null,stop:null}};
const snapshot={available:true,busy:false,canCancel:false,uncertain:false,code:null,revision:1,session,stdout:'',stderr:''};
const SSR={...C,ssrRender};
const rewindUnavailable={available:false,busy:false,code:null,revision:0,session:null,uncertain:false,point_ages_ms:{},stop_target:null};
test('ordinary MicroVM runs uname with the ready workload identity and ignores Cancel',()=>{
 const calls=[];
 const panel=C.setup({snapshot,rewind:rewindUnavailable},{expose(){},emit:(...args)=>calls.push(args)});
 panel.cancel();
 assert.deepEqual(calls,[]);
 panel.run();
 assert.deepEqual(calls,[['action',{op:'run',workload_id:'workload-test',generation:1,command_utf8:'uname -m',cwd:'',stdin_b64:'',timeout_ms:30000}]]);
});

test('ordinary MicroVM exposes distinct Run, Cancel and Stop controls to both collectors',async()=>{
 const html=await renderToString(createSSRApp(SSR,{snapshot,rewind:rewindUnavailable}));
 assert.doesNotMatch(html,/data-testid="restore-duration"/);
 const buttons=[...html.matchAll(/<button\b([^>]*)>(Run command|Cancel command|Stop capsule)<\/button>/g)].map(([,attributes,name],index)=>{
  const values=new Map([...attributes.matchAll(/([\w-]+)(?:="([^"]*)")?/g)].map(([,key,value])=>[key,value??'']));
  const y=20+index*45;
  return {
   id:values.get('id'),nodeType:1,tagName:'BUTTON',localName:'button',textContent:name,
   childNodes:[{nodeType:3,nodeValue:name}],ownerDocument:{getElementById:()=>null},
   getAttribute:key=>values.get(key)??null,hasAttribute:key=>values.has(key),
   closest:()=>null,matches:()=>false,
   getBoundingClientRect:()=>({x:20,y,width:90,height:35,left:20,top:y,right:110,bottom:y+35}),
  };
 });
 const expected=[['run','Run command',true],['cancel','Cancel command',false],['stop','Stop capsule',true]];
 const root={querySelectorAll:()=>buttons.filter(button=>button.hasAttribute('data-semantic-anchor'))};
 assertAnchoredControls(buttons);
 assert.equal(buttons[0].getAttribute('type'),'submit');
 const {controls,skipped}=collectAgentControls(root);
 assert.deepEqual(skipped,[]);
 assert.deepEqual(controls.map(({id,enabled})=>[id,enabled]),expected.map(([op,,enabled])=>[`guest-command-${op}`,enabled]));
 const {rows}=collectQaAnchors(root,{innerWidth:200,innerHeight:200,getComputedStyle:()=>({})});
 assert.deepEqual(rows.map(({anchor,role,name})=>[anchor,role,name]),expected.map(([op,name])=>[`capsule/microvm/commands/${op}`,'button',name]));
});
test('unmeasured restore is neutral and never reports a fabricated time',async()=>{const html=await renderToString(createSSRApp(SSR,{snapshot,rewind:{...rewindUnavailable,available:true}}));assert.match(html,/Not measured yet/);assert.doesNotMatch(html,/data-testid="restore-duration"[^>]*>Unavailable/);assert.doesNotMatch(html,/>0(?:\.0)? ms</);});
test('live workload has capsule ID and host-only paired terminal projection',()=>{const calls=[],p=C.setup({snapshot,terminalComponent:{},terminalBroker:{open(){}}},{expose(){},emit:(...a)=>calls.push(a)});assert.equal(p.terminalTarget.value.kind,'microvm');assert.equal(p.terminalTarget.value.workloadId,'workload-test');assert.equal(p.terminalTarget.value.ownerId,'actor-test');assert.equal(p.terminalTarget.value.surfaceId,undefined);p.toggleTerminal();assert.equal(p.terminalOpen.value,true);assert.equal(p.terminalStarted.value,true);assert.deepEqual(calls,[]);assert.match(source,/Host paired terminal/);assert.match(source,/:paired-target="terminalTarget"/);});
test('invalid snapshot cannot launch a host pair or expose a forged workload',()=>{const p=C.setup({snapshot:{...snapshot,session:{...session,owner_id:'bad\nowner'}},terminalComponent:{},terminalBroker:{open(){}}},{expose(){},emit(){throw Error('no authority action');}});assert.equal(p.terminalTarget.value,null);p.toggleTerminal();assert.equal(p.terminalOpen.value,false);});
test('App forwards the existing host terminal capability to workload panel',()=>{const app=readFileSync(new URL('../src/App.vue',import.meta.url),'utf8');const workload=app.match(/<template #workload[^]*?<\/template>/)?.[0]??'';assert.match(workload,/terminal-component="TerminalDeckView"/);assert.match(workload,/:terminal-broker="props.terminalBroker"/);assert.match(workload,/:terminal-session-port="props.terminalSessionPort"/);assert.match(workload,/:host-providers="props.hostProviders"/);});
