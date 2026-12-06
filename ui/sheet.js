// The reading sheet: a long answer, code or a list, shown whole beside her (what she says is only the spoken part).
// A small markdown renderer: text is escaped first, so nothing the model writes can become HTML.

const esc = s => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function inline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>");
}

// code has brackets, semicolons, «=» and indentation; prose has sentences
function looksLikeCode(s) {
  const lines = s.split("\n").filter(l => l.trim());
  const codey = lines.filter(l => /[{};=<>]|^\s{2,}\S|\(\)|=>|^\s*(def|function|class|import|return|if|for|while|const|let|var|#include)\b/.test(l)).length;
  return lines.length > 0 && codey / lines.length > 0.3;
}

export function render(md) {
  const out = [], lines = md.replace(/\r/g, "").split("\n");
  let para = [], list = null;
  const flush = () => {
    if (para.length) { out.push(`<p>${inline(para.join(" "))}</p>`); para = []; }
    if (list) { out.push(`<${list.tag}>${list.items.map(i => `<li>${inline(i)}</li>`).join("")}</${list.tag}>`); list = null; }
  };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    const fence = l.match(/^\s*```\s*([\w+#.-]*)\s*(.*)$/);
    if (fence) {                                      // a code block (also one opened mid-line: «Here: ```python»)
      flush();
      const code = []; let j = i + 1;
      if (fence[2] && !fence[2].includes("```")) code.push(fence[2]);
      for (; j < lines.length && !/^\s*```/.test(lines[j]); j++) code.push(lines[j]);
      // a block of text (a recipe, steps, a letter: «text», «md», or no language and no code in it) is shown as text
      const lang = (fence[1] || "").toLowerCase(), body = code.join("\n");
      const texty = ["text", "txt", "md", "markdown", "plain", "plaintext"].includes(lang) || (!lang && !looksLikeCode(body));
      if (texty) out.push(`<div class="textblock">${render(body)}</div>`);
      else out.push(`<div class="code">${lang ? `<span class="lang">${esc(lang)}</span>` : ""}<button class="copy-code" data-i18n-title="sheet.copy">⧉</button><pre><code>${esc(body)}</code></pre></div>`);
      i = j; continue;
    }
    const h = l.match(/^(#{1,4})\s+(.*)/);
    if (h) { flush(); out.push(`<h${Math.min(4, h[1].length + 1)}>${inline(h[2])}</h${Math.min(4, h[1].length + 1)}>`); continue; }
    const ul = l.match(/^\s*[-*•]\s+(.*)/), ol = l.match(/^\s*\d+[.)]\s+(.*)/);
    if (ul || ol) {
      const tag = ul ? "ul" : "ol";
      if (para.length) { const p = para; para = []; out.push(`<p>${inline(p.join(" "))}</p>`); }
      if (list && list.tag !== tag) flush();
      list ??= { tag, items: [] };
      list.items.push((ul || ol)[1]); continue;
    }
    if (!l.trim()) { flush(); continue; }
    if (list) flush();
    para.push(l.trim());
  }
  flush();
  return out.join("");
}

// fences written mid-line («…here it is: ```python», «``` Done.») go on lines of their own first
export function normalize(md) {
  return md.replace(/([^\n])[ \t]*```/g, "$1\n```").replace(/```[ \t]+(\S)/g, "```\n$1");
}
