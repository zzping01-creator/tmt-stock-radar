/* 业绩前瞻底稿出 PDF（每家一页，A4 横向），和网页用同一套渲染（assets/tab_preview.js）。只在本地 / 对话里跑：
     python3 -I scripts/previews.py --json /tmp/pv.json
     node scripts/previews_pdf.js /tmp/pv.json 输出.pdf
   明文 json 和 PDF 含 Bloomberg 数字，只放项目文件夹，不入库。 */
const fs = require("fs"), path = require("path"), { chromium } = require("playwright");
const [src, out] = process.argv.slice(2), root = path.join(__dirname, "..");
const rd = f => fs.readFileSync(path.join(root, f), "utf8");
(async () => {
  const D = JSON.parse(fs.readFileSync(src, "utf8"));
  const css = rd("assets/site.css") + rd("catalyst.html").match(/<style>([\s\S]*?)<\/style>/)[1] + `
    body{background:#fff;margin:0}
    .pvc{break-after:page;break-inside:avoid;font-size:12px;line-height:1.5;padding-top:8px}.pvc:last-child{break-after:auto}
    .pvc .g{grid-template-columns:1.15fr 1fr}.pvc h4{margin-top:9px}.pvc table{font-size:11.5px}.pvc td,.pvc th{padding:2.5px 4px}.pvc .pvscroll{overflow:visible}`;
  const b = await chromium.launch(), p = await b.newPage({ viewport: { width: 1215, height: 900 } });
  await p.setContent(`<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><title>业绩前瞻底稿</title><style>${css}</style><div id="r"></div></html>`);
  await p.addScriptTag({ content: rd("assets/site.js") });
  await p.addScriptTag({ content: rd("assets/tab_preview.js") });
  await p.evaluate(D => D.items.forEach(x => document.getElementById("r").appendChild(ZZ.previewCard(x, D))), D);
  await p.pdf({ path: out, format: "A4", landscape: true, scale: 0.86, printBackground: true, margin: { top: "10mm", bottom: "10mm", left: "10mm", right: "10mm" } });
  await b.close();
  console.log(`PDF：${D.items.length} 家`);
})();
