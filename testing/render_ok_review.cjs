// Exercise the actual review renderer against source-backed backend responses.
const fs=require('node:fs'),vm=require('node:vm');
class Element{constructor(tag){this.tag=tag;this.children=[];this.events={};this.dataset={};this.disabled=false;}appendChild(el){this.children.push(el);}setAttribute(k,v){this[k]=v;}addEventListener(k,v){this.events[k]=v;}}
async function render(result){
 const root=new Element('div'),window={},calls=[],original=JSON.stringify(result);
 vm.runInNewContext(fs.readFileSync('web-staging/identity-review.js','utf8'),{window,document:{createElement:t=>new Element(t)},URL});
 window.CCIdentityReview.render(root,result,async(id,action)=>calls.push({id,action}),async()=>{});
 const walk=n=>[n,...n.children.flatMap(walk)];
 const buttons=walk(root).filter(n=>n.tag==='button'&&['Accept match','Confirm this record'].includes(n.textContent));
 for(const b of buttons)await b.events.click();
 return{visible:calls.map(c=>c.id),choiceCount:buttons.length,fullSignedSetUnchanged:original===JSON.stringify(result)};
}
(async()=>{const input=JSON.parse(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify({before:await render(input.before),after:await render(input.after)}));})();
