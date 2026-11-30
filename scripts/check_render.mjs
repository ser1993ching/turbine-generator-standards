// 用 GitHub 官方 /markdown 接口做「最终裁决」：每个公式是否真能渲染。
// 判定口径：输入里的公式个数（$$...$$ 算 1 个，$...$ 每 2 个算 1 个）
// 必须等于返回 HTML 里 <math-renderer> 的个数。
// 用法: node scripts/_ghmath.mjs [文件...]
import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';

const token = execSync('gh auth token', { encoding: 'utf8' }).trim();
const files = process.argv.slice(2).length
  ? process.argv.slice(2)
  : fs.readdirSync('standards').filter((f) => f.endsWith('.md')).map((f) => path.join('standards', f));

const DISPLAY = /\$\$[\s\S]*?\$\$/g;
const pairs = (s) =>
  (s.match(DISPLAY) || []).length + (s.replace(DISPLAY, '').match(/(?<!\\)\$/g) || []).length / 2;
const outN = (h) => (h.match(/<math-renderer/g) || []).length;

async function renderOnce(md) {
  const r = await fetch('https://api.github.com/markdown', {
    method: 'POST',
    headers: { Accept: 'application/vnd.github+json', Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: md, mode: 'gfm' }),
  });
  if (!r.ok) throw new Error(`${r.status} ${(await r.text()).slice(0, 150)}`);
  return r.text();
}

async function render(md) {
  let err;
  for (let i = 0; i < 4; i += 1) {
    try { return await renderOnce(md); } catch (e) { err = e; await new Promise((s) => setTimeout(s, 700 * (i + 1))); }
  }
  throw err;
}

function blocks(text) {
  const tables = (text.match(/<table[\s\S]*?<\/table>/g) || []).filter((t) => t.includes('$'));
  const rest = text.replace(/<table[\s\S]*?<\/table>/g, '\n\n').split(/\n{2,}/).filter((p) => p.includes('$'));
  return [...tables.map((t) => ({ kind: '表', t })), ...rest.map((t) => ({ kind: '正文段', t }))];
}

let bad = 0;
for (const f of files) {
  const name = path.basename(f);
  const bs = blocks(fs.readFileSync(f, 'utf8'));
  if (!bs.length) continue;
  const md = bs.map((b) => b.t).join('\n\n');
  let html;
  try { html = await render(md); } catch (e) { console.log(`! ${name}: ${e.message}`); continue; }
  const want = pairs(md), got = outN(html);
  if (want === got) { console.log(`✓ ${name}: ${want} 个公式全部渲染`); continue; }
  bad += 1;
  console.log(`✗ ${name}: 期望 ${want}，渲染 ${got}`);
  for (const [i, b] of bs.entries()) {
    let h;
    try { h = await render(b.t); } catch { continue; }
    const nIn = pairs(b.t), nOut = outN(h);
    if (nIn === nOut) continue;
    console.log(`    ${b.kind}#${i + 1}: ${nIn} → ${nOut}`);
    for (const m of b.t.matchAll(/(?<!\\)\$([^$\n]+?)(?<!\\)\$/g)) {
      if (!h.includes(`$${m[1]}$`)) console.log(`      未渲染: $${m[1].slice(0, 90)}$`);
    }
  }
}
console.log(`\n渲染异常的文档 ${bad} 份`);
