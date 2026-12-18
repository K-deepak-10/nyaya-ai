// Defensive Markdown clean-up. The backend already sanitises answers; this is a second safety net
// (e.g. for older saved conversations). Code blocks are never touched.
const NAMED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#39': "'" };

export function decodeEntities(s) {
  return s
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => safeChar(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => safeChar(parseInt(d, 10)))
    .replace(/&([a-z]+|#39);/gi, (m, n) => (n.toLowerCase() in NAMED ? NAMED[n.toLowerCase()] : m));
}

function safeChar(code) {
  if (!Number.isFinite(code) || code < 32 || code > 0x10ffff) return '';
  return String.fromCodePoint(code);
}

export function normalizeMarkdown(text) {
  if (!text) return '';
  return text
    .split(/(```[\s\S]*?```)/g)
    .map((part) => {
      if (part.startsWith('```')) return part;
      return decodeEntities(part)
        .replace(/\\([*_#|[\]()>~`.!+-])/g, '$1')
        .replace(/[\u200b\u200c\u200d\ufeff]/g, '');
    })
    .join('')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

// [S1] -> [S1](#cite-1) so the renderer can turn it into a button. Code blocks are skipped.
export function linkCitations(text) {
  return text
    .split(/(```[\s\S]*?```)/g)
    .map((part) => (part.startsWith('```') ? part : part.replace(/\[S(\d{1,2})\](?!\()/g, '[S$1](#cite-$1)')))
    .join('');
}
