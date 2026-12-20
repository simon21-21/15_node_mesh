const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const {marked}=require('marked'),{chromium}=require('playwright');
process.chdir(__dirname);
const css=`
@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;background:#dae4e6;color:#182c38;font:10.6pt/1.69 "Microsoft YaHei",Arial,sans-serif}
section{background:#fff;width:210mm;height:297mm;position:relative;margin:7mm auto;padding:13mm 15mm 14mm}
header,footer{display:flex;justify-content:space-between;align-items:center;color:#126b69;font:700 8.4pt Arial;letter-spacing:1.1pt}
header{border-bottom:2px solid #126b69;padding-bottom:3mm;margin-bottom:6mm}
footer{position:absolute;bottom:9mm;left:15mm;right:15mm;border-top:1px solid #bed2d6;padding-top:2.7mm;color:#45626b;letter-spacing:.7pt}
h1,h2,h3{color:#113746;font-weight:700;line-height:1.35;margin:0}
h1{font-size:21pt;letter-spacing:-.6pt}
.subtitle{font-size:13pt;color:#2c7777;margin:1mm 0 6mm}
h2{font-size:15pt;margin:4.5mm 0 2.6mm}
h3{font-size:11.4pt;color:#116562;margin:4mm 0 1.8mm}
p{margin:0 0 2.5mm;text-align:justify}
a{color:#105e79;text-decoration:underline;text-decoration-color:#92bcc4;text-underline-offset:2px}
.eq{background:#f2f6f6;border-left:2.5px solid #238281;padding:2.1mm 2mm;text-align:center;font:italic 11.3pt/1.45 Cambria,"Microsoft YaHei";margin:2.6mm 0 3.2mm}
sub,sup{font-size:72%;line-height:0}
table{border-collapse:collapse;width:100%;font-size:9.35pt;margin:2.5mm 0 3.2mm;border-top:1.2pt solid #327073;border-bottom:1pt solid #327073}
th,td{text-align:left;padding:1.25mm 1.4mm}
th{color:#165456;border-bottom:.7pt solid #82a5ac}
tr:nth-child(even){background:#f0f6f6}
.pair,.wide{display:flex;width:180mm;gap:4mm;margin:3mm 0 1mm}
.pair img{width:88mm;height:61mm}
.wide img{width:180mm;height:78mm}
.pair+p,.wide+p{font-size:9.25pt;line-height:1.6;color:#354d58}
strong{color:#0c5558}
ol{padding-left:6mm;font:9.5pt/1.48 Arial,"Microsoft YaHei"}
li{margin-bottom:1.6mm;padding-left:1mm}
pre{font:9.6pt/1.6 Consolas;background:#edf4f4;padding:2.5mm 4mm}
section:nth-child(5){font-size:10.1pt}section:nth-child(5) table{font-size:9.5pt}section:nth-child(5) ol{font-size:9.6pt}
@media print{body{background:white}section{margin:0;break-after:page}section:last-child{break-after:auto}}
`;
const sections=fs.readFileSync('paper.md','utf8').split(/\r?\n---\r?\n/);
const parts=sections.map((s,i)=>'<section><header><span>CAVE　 /　 TUNNEL MONITORING</span><span>METHODS　 ·　 2026.12</span></header><article>'+marked(s)+'</article><footer><span>FIELD INSPECTION　 /　 SENSOR NETWORKS</span><span>0'+(i+1)+'　 /　 0'+sections.length+'</span></footer></section>');
const html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>视觉核验驱动的隧道异构感知与自适应采样</title><style>'+css+'</style><body>'+parts.join('')+'</body></html>';
fs.writeFileSync('paper.html',html);
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
 const p=await browser.newPage();
 await p.route('https://**/*',route=>route.abort());
 await p.goto(pathToFileURL(path.join(__dirname,'paper.html')).href);
 await p.emulateMedia({media:'print'});
 const audit=await p.evaluate(async()=>{
  await document.fonts.ready;
  if([...document.images].some(im=>!im.naturalWidth))throw Error('Missing figure');
  return [...document.querySelectorAll('section')].map(s=>Math.round(s.querySelector('footer').getBoundingClientRect().top-s.querySelector('article').getBoundingClientRect().bottom));
 });
 console.log('Footer clearances (px)',audit);
 await p.pdf({path:'paper.pdf',preferCSSPageSize:true,printBackground:true});
 if(audit.some(gap=>gap<8))throw Error('Tight layout');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

