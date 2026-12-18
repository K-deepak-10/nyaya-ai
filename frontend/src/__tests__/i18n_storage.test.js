import { describe, expect, it } from 'vitest';
import { STRINGS, SUGGESTIONS, errorText } from '../i18n.js';
import { loadChats, loadLanguage, saveChats, titleFrom } from '../storage.js';

const keys = (o, p = '') => Object.entries(o).flatMap(([k, v]) => (v && typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]));

describe('i18n', () => {
  it('Tamil has every key English has, and none empty', () => {
    expect(keys(STRINGS.ta).sort()).toEqual(keys(STRINGS.en).sort());
    for (const k of keys(STRINGS.ta)) {
      const v = k.split('.').reduce((o, p) => o[p], STRINGS.ta);
      expect(String(v).trim().length, k).toBeGreaterThan(0);
    }
  });
  it('Tamil strings really are Tamil script', () => {
    expect(/[\u0B80-\u0BFF]/.test(STRINGS.ta.welcomeTitle)).toBe(true);
    expect(/[\u0B80-\u0BFF]/.test(STRINGS.ta.errors.network)).toBe(true);
  });
  it('every server error code has a friendly message', () => {
    for (const c of ['rate_limited', 'llm_busy', 'llm_unavailable', 'llm_not_configured', 'kb_unavailable', 'network', 'timeout']) {
      expect(errorText('en', c)).not.toBe(STRINGS.en.errors.fallback);
    }
    expect(errorText('en', 'something_new')).toBe(STRINGS.en.errors.fallback);
  });
  it('suggestions are sent in English and shown in both languages', () => {
    for (const s of SUGGESTIONS) {
      expect(s.q.length).toBeGreaterThan(10);
      expect(/[\u0B80-\u0BFF]/.test(s.ta)).toBe(true);
    }
  });
});

const fakeStore = () => {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v) };
};

describe('storage', () => {
  it('round-trips and sorts conversations, capped at 30', () => {
    const s = fakeStore();
    const chats = Array.from({ length: 35 }, (_, i) => ({ id: `c${i}`, title: `t${i}`, updated: i, messages: [{ id: 'm', role: 'user', content: 'x' }] }));
    expect(saveChats(chats, s)).toBe(true);
    const back = loadChats(s);
    expect(back).toHaveLength(30);
    expect(back[0].id).toBe('c34');
  });
  it('survives corrupted storage', () => {
    const s = fakeStore();
    s.setItem('nyaya-ai.chats.v2', '{not json');
    expect(loadChats(s)).toEqual([]);
    s.setItem('nyaya-ai.chats.v2', '{"a":1}');
    expect(loadChats(s)).toEqual([]);
    expect(loadLanguage({ getItem: () => { throw new Error('blocked'); } })).toBe('en');
  });
  it('does not crash when storage is full', () => {
    expect(saveChats([{ id: 'a', title: '', updated: 1, messages: [] }], { setItem: () => { throw new Error('quota'); } })).toBe(false);
  });
  it('shortens long titles', () => {
    expect(titleFrom('x'.repeat(80)).length).toBe(48);
  });
});
