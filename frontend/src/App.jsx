import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Menu, Scale } from 'lucide-react';
import { ApiError, getHealth, getResources, sendChat } from './api.js';
import { SUGGESTIONS, tr } from './i18n.js';
import { loadChats, loadLanguage, newId, saveChats, saveLanguage, titleFrom } from './storage.js';
import Composer from './components/Composer.jsx';
import Message from './components/Message.jsx';
import ResourcesModal from './components/ResourcesModal.jsx';
import Sidebar from './components/Sidebar.jsx';

const HISTORY_TURNS = 12;
const HISTORY_CHARS = 1500; // the server limit per item is 4000; assistant answers are trimmed before being sent back

const toHistory = (messages) =>
  messages
    .filter((m) => !m.error)
    .slice(-HISTORY_TURNS)
    .map((m) => ({ role: m.role, content: (m.role === 'user' ? m.content : m.answer || '').slice(0, HISTORY_CHARS) }))
    .filter((m) => m.content.trim());

export default function App() {
  const [lang, setLang] = useState(loadLanguage);
  const [chats, setChats] = useState(loadChats);
  const [activeId, setActiveId] = useState(null);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [health, setHealth] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth > 760);
  const [helpOpen, setHelpOpen] = useState(false);
  const [resources, setResources] = useState(null);
  const abortRef = useRef(null);
  const endRef = useRef(null);
  const t = tr(lang);

  const active = chats.find((c) => c.id === activeId) || null;
  const messages = active?.messages || [];

  // ---- effects (all synchronous callbacks; cleanups are real functions)
  useEffect(() => {
    document.documentElement.lang = lang;
    saveLanguage(lang);
  }, [lang]);

  useEffect(() => {
    saveChats(chats);
  }, [chats]);

  useEffect(() => {
    let alive = true;
    const check = () => {
      getHealth()
        .then((h) => alive && setHealth(h))
        .catch(() => alive && setHealth({ status: 'offline' }));
    };
    check();
    const id = setInterval(check, 60000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end', behavior: 'smooth' });
  }, [messages.length, loading]);

  useEffect(() => {
    if (!helpOpen || resources) return undefined;
    let alive = true;
    getResources()
      .then((r) => alive && setResources(r))
      .catch(() => alive && setResources({ helplines: [{ id: 'emergency', name: 'National Emergency Number', number: '112', note: '' }], links: [] }));
    return () => {
      alive = false;
    };
  }, [helpOpen, resources]);

  // ---- actions
  const patchChat = useCallback((id, fn) => {
    setChats((prev) => prev.map((c) => (c.id === id ? { ...fn(c), updated: Date.now() } : c)));
  }, []);

  const send = useCallback(
    async (text, display, baseMessages) => {
      const message = text.trim();
      if (!message || loading) return;

      let chatId = activeId;
      const history = toHistory(baseMessages ?? chats.find((c) => c.id === chatId)?.messages ?? []);
      const userMsg = { id: newId(), role: 'user', content: message, ...(display ? { display } : {}) };

      if (!chatId) {
        chatId = newId();
        setChats((prev) => [{ id: chatId, title: titleFrom(display || message), updated: Date.now(), messages: [userMsg] }, ...prev]);
        setActiveId(chatId);
      } else {
        patchChat(chatId, (c) => ({ ...c, messages: [...c.messages, userMsg] }));
      }
      setInput('');
      setLoading(true);
      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const res = await sendChat({ message, history, language: lang, signal: controller.signal });
        const reply = {
          id: newId(), role: 'assistant', answer: res.answer, language: res.language,
          retrieval: res.retrieval, sources: res.sources, unverified: res.unverified_references, emergency: res.emergency,
        };
        patchChat(chatId, (c) => ({ ...c, messages: [...c.messages, reply] }));
      } catch (err) {
        const code = err instanceof ApiError ? err.code : 'fallback';
        if (code !== 'cancelled') {
          const failure = { id: newId(), role: 'assistant', error: { code }, retryText: message, retryDisplay: display };
          patchChat(chatId, (c) => ({ ...c, messages: [...c.messages, failure] }));
        }
      } finally {
        setLoading(false);
        abortRef.current = null;
      }
    },
    [activeId, chats, lang, loading, patchChat],
  );

  const retry = (failed) => {
    // drop the failed reply and the question that caused it, then ask again with a clean history
    const idx = messages.findIndex((m) => m.id === failed.id);
    const base = messages.slice(0, Math.max(0, idx - 1));
    patchChat(activeId, (c) => ({ ...c, messages: base }));
    send(failed.retryText, failed.retryDisplay, base);
  };

  const newChat = () => {
    abortRef.current?.abort('cancelled');
    setActiveId(null);
    setInput('');
    if (window.innerWidth <= 760) setSidebarOpen(false);
  };

  const selectChat = (id) => {
    abortRef.current?.abort('cancelled');
    setActiveId(id);
    if (window.innerWidth <= 760) setSidebarOpen(false);
  };

  const deleteChat = (id) => {
    setChats((prev) => prev.filter((c) => c.id !== id));
    if (id === activeId) setActiveId(null);
  };

  const status = health?.status;
  const pill =
    !health ? { cls: 'wait', text: t.statusChecking }
    : status === 'ok' ? { cls: 'ok', text: t.statusOk }
    : status === 'degraded' ? { cls: 'warn', text: t.statusDegraded }
    : { cls: 'bad', text: health.status === 'offline' ? t.errors.network.split('.')[0] : t.statusUnavailable };

  return (
    <div className="app">
      <Sidebar
        t={t} lang={lang} onLang={setLang} chats={chats} activeId={activeId}
        onSelect={selectChat} onNew={newChat} onDelete={deleteChat}
        onHelp={() => setHelpOpen(true)} open={sidebarOpen} onClose={() => setSidebarOpen(false)}
      />

      <main className="main">
        <header className="topbar">
          <button type="button" className="icon-btn menu" onClick={() => setSidebarOpen((v) => !v)} aria-label={sidebarOpen ? t.closeMenu : t.openMenu}>
            <Menu size={19} />
          </button>
          <span className="crumb">{active?.title || t.newChat}</span>
          <span className={`status ${pill.cls}`} role="status" title={health?.knowledge_base ? `${health.knowledge_base.total_chunks} passages` : ''}>
            <i aria-hidden="true" /> {pill.text}
          </span>
        </header>

        <div className="chat-area" role="log" aria-live="polite" aria-relevant="additions">
          {messages.length === 0 ? (
            <section className="welcome">
              <div className="welcome-icon"><Scale size={26} aria-hidden="true" /></div>
              <h1>{t.welcomeTitle}</h1>
              <p>{t.welcomeSub}</p>
              <div className="try-label">{t.tryAsking}</div>
              <div className="suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s.q} type="button" onClick={() => send(s.q, lang === 'ta' ? s.ta : undefined)} disabled={loading} lang={lang}>
                    {lang === 'ta' ? s.ta : s.en}
                  </button>
                ))}
              </div>
            </section>
          ) : (
            <div className="thread">
              {messages.map((m) => (
                <Message key={m.id} msg={m} t={t} lang={lang} onRetry={retry} />
              ))}
              {loading && (
                <div className="msg assistant" aria-live="polite">
                  <div className="typing"><span /><span /><span /><em>{t.sending}</em></div>
                </div>
              )}
            </div>
          )}
          <div ref={endRef} />
        </div>

        <Composer value={input} onChange={setInput} onSend={(v) => send(v)} onStop={() => abortRef.current?.abort('cancelled')} loading={loading} t={t} />
      </main>

      {helpOpen && <ResourcesModal data={resources} onClose={() => setHelpOpen(false)} t={t} />}
    </div>
  );
}
