// 用真实 KaTeX 逐个校验公式能否解析（GitHub/Gitee 前端用 MathJax，但 KaTeX 报错的
// 写法在 MathJax 里也会出红字错误，且 KaTeX 能给出准确原因）。
//
// 依赖：`cd _tools && npm i katex`（_tools/ 不入库）
// 用法：node scripts/check_math.mjs [文件...]
import fs from 'node:fs';
import path from 'node:path';

let katex;
try {
  katex = (await import('../_tools/node_modules/katex/dist/katex.mjs')).default;
} catch {
  console.error('缺少 katex：先执行 `mkdir -p _tools && cd _tools && npm i katex`');
  process.exit(2);
}

const ENT = [[/&lt;/g, '<'], [/&gt;/g, '>'], [/&amp;/g, '&'], [/&nbsp;/g, ' '], [/&quot;/g, '"'], [/&#39;/g, "'"]];
const dec = (s) =>
  ENT.reduce((a, [re, to]) => a.replace(re, to), s)
    // 数字实体（我们用 &#95; 屏蔽下划线，GitHub 渲染前会解码）
    .replace(/&#(\d+);/g, (_, d) => String.fromCharCode(Number(d)));

const files = process.argv.slice(2).length
  ? process.argv.slice(2)
  : fs.readdirSync('standards').filter((f) => f.endsWith('.md')).map((f) => path.join('standards', f));

const MATH = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g;
const stats = new Map();       // error message -> {n, samples}
const rows = [];

function where(text, idx) {
  // 判断公式是否在表格单元格里，并报出第几个表和本行原文
  const before = text.slice(0, idx);
  const tblPos = before.lastIndexOf('<table');
  if (tblPos < 0) return { inTable: false };
  const tblIdx = (text.slice(0, tblPos).match(/<table/g) || []).length + 1;
  const tdPos = before.lastIndexOf('<td');
  const closed = text.slice(tdPos, idx).includes('</td>');
  return { inTable: !closed, tblIdx };
}

for (const f of files) {
  const text = fs.readFileSync(f, 'utf8');
  const name = path.basename(f);
  let m;
  MATH.lastIndex = 0;
  while ((m = MATH.exec(text))) {
    const src = dec(m[1] ?? m[2]);
    const display = m[1] != null;
    const w = where(text, m.index);
    let err = null;
    try {
      katex.renderToString(src, { displayMode: display, throwOnError: true, strict: 'ignore', trust: false });
    } catch (e) {
      err = e.message.replace(/^KaTeX parse error:\s*/, '').split('\n')[0].slice(0, 90);
    }
    // HTML 解析风险：单元格里的 < 后面跟字母，会被浏览器当成标签开始
    const raw = m[1] ?? m[2];
    if (w.inTable && /<[a-zA-Z/]/.test(raw)) err = (err ? err + ' | ' : '') + 'HTML 标签风险: < 会被解析成标签';
    if (err) {
      const key = err.slice(0, 60);
      const rec = stats.get(key) || { n: 0, samples: [] };
      rec.n += 1;
      if (rec.samples.length < 3) rec.samples.push(`${name}${w.inTable ? ` [表${w.tblIdx}]` : ' [正文]'}: ${src.trim().slice(0, 70)}`);
      stats.set(key, rec);
      rows.push({ name, tbl: w.tblIdx, inTable: w.inTable, err, src: src.trim() });
    }
  }
}

const total = [...stats.values()].reduce((a, b) => a + b.n, 0);
console.log(`扫描 ${files.length} 份文档，渲染失败 ${total} 处，其中表格内 ${rows.filter((r) => r.inTable).length} 处\n`);
[...stats.entries()].sort((a, b) => b[1].n - a[1].n).forEach(([err, v]) => {
  console.log(`■ ${v.n} 处 — ${err}`);
  v.samples.forEach((s) => console.log(`   ${s}`));
  console.log();
});
fs.writeFileSync('_meta/math_fail.json', JSON.stringify(rows, null, 1));
console.log('明细已写 _meta/math_fail.json');
