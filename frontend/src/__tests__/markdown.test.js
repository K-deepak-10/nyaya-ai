import { describe, expect, it } from 'vitest';
import { decodeEntities, linkCitations, normalizeMarkdown } from '../markdown.js';

describe('normalizeMarkdown', () => {
  it('repairs the malformed output seen in the first version', () => {
    const out = normalizeMarkdown('**FIR**&#x20;means \\*\\*First\\*\\* Information&nbsp;Report &amp; more \\# x \\| y');
    expect(out).toBe('**FIR** means **First** Information Report & more # x | y');
  });
  it('decodes numeric, hex and named entities safely', () => {
    expect(decodeEntities('&#65;&#x42;&lt;&gt;&quot;')).toBe('AB<>"');
    expect(decodeEntities('&#0;&#x110000;')).toBe('');
    expect(decodeEntities('&unknownthing;')).toBe('&unknownthing;');
  });
  it('leaves code fences untouched', () => {
    const md = 'a &amp; b\n\n```\nx \\* y &amp; z\n```';
    expect(normalizeMarkdown(md)).toBe('a & b\n\n```\nx \\* y &amp; z\n```');
  });
  it('keeps tables, headings and lists intact', () => {
    const md = '## Title\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n1. one\n2. two';
    expect(normalizeMarkdown(md)).toBe(md);
  });
  it('handles empty input', () => {
    expect(normalizeMarkdown('')).toBe('');
    expect(normalizeMarkdown(null)).toBe('');
  });
});

describe('linkCitations', () => {
  it('turns [S1] into an internal link', () => {
    expect(linkCitations('See [S1] and [S12].')).toBe('See [S1](#cite-1) and [S12](#cite-12).');
  });
  it('skips code and existing links', () => {
    expect(linkCitations('```\n[S1]\n```')).toBe('```\n[S1]\n```');
    expect(linkCitations('[S1](http://x)')).toBe('[S1](http://x)');
  });
});
