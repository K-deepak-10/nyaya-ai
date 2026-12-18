// Conversation history lives only in this browser (localStorage). Nothing is sent to a server for storage.
const KEY = 'nyaya-ai.chats.v2';
const LANG_KEY = 'nyaya-ai.lang';
const MAX_CHATS = 30;
const MAX_MESSAGES = 60;

export function loadChats(store = globalThis.localStorage) {
  try {
    const raw = store?.getItem(KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((c) => c && typeof c.id === 'string' && Array.isArray(c.messages))
      .map((c) => ({ id: c.id, title: String(c.title || ''), updated: Number(c.updated) || 0, messages: c.messages.slice(-MAX_MESSAGES) }));
  } catch {
    return [];
  }
}

export function saveChats(chats, store = globalThis.localStorage) {
  try {
    const trimmed = [...chats].sort((a, b) => b.updated - a.updated).slice(0, MAX_CHATS);
    store?.setItem(KEY, JSON.stringify(trimmed));
    return true;
  } catch {
    return false; // storage full or blocked: the app keeps working in memory
  }
}

export function loadLanguage(store = globalThis.localStorage) {
  try {
    const v = store?.getItem(LANG_KEY);
    return v === 'ta' ? 'ta' : 'en';
  } catch {
    return 'en';
  }
}

export function saveLanguage(lang, store = globalThis.localStorage) {
  try {
    store?.setItem(LANG_KEY, lang);
  } catch {
    /* ignore */
  }
}

export const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
export const titleFrom = (text) => (text.length > 48 ? `${text.slice(0, 47)}…` : text);
