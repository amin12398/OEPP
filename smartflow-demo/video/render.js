// node render.js <en|fr> <début> <fin> <dossier> [images par seconde]
const {chromium}=require('playwright'),fs=require('fs'),path=require('path');
const [,,l,a,z,out,fps=20]=process.argv;(async()=>{fs.mkdirSync(out,{recursive:true});const b=await chromium.launch();
const p=await b.newPage({viewport:{width:405,height:720},deviceScaleFactor:8/3});await p.goto('file://'+path.join(__dirname,'promo.html')+'?l='+l);await p.evaluate(()=>document.fonts.ready);
let last,hold=0,list='';const put=()=>{if(last)list+=`file '${path.resolve(last)}'\nduration ${(hold/fps).toFixed(4)}\n`};
for(let i=Math.round(a*fps);i<z*fps;i++){const ch=await p.evaluate(t=>render(t),i/fps);if(ch||!last){put();last=`${out}/${String(i).padStart(4,'0')}.jpg`;hold=0;await p.screenshot({path:last,type:'jpeg',quality:93})}hold++}
put();fs.writeFileSync(`${out}/list-${String(a).padStart(2,'0')}.txt`,list);await b.close()})().catch(e=>{console.error(e);process.exit(1)});
