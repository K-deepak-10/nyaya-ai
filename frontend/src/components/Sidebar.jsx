import React from 'react';
import { HelpCircle, Languages, MessageSquare, Plus, Scale, Trash2, X } from 'lucide-react';

export default function Sidebar({ t, lang, onLang, chats, activeId, onSelect, onNew, onDelete, onHelp, open, onClose }) {
  const sorted = [...chats].sort((a, b) => b.updated - a.updated);
  return (
    <>
      {open && <div className="scrim" onClick={onClose} aria-hidden="true" />}
      <aside className={`sidebar ${open ? 'open' : ''}`} aria-label="Navigation">
        <div className="brand">
          <div className="brand-icon"><Scale size={19} aria-hidden="true" /></div>
          <div><b>{t.appName}</b><small>{t.tagline}</small></div>
          <button type="button" className="icon-btn mobile-close" onClick={onClose} aria-label={t.closeMenu}><X size={18} /></button>
        </div>

        <button type="button" className="new-chat" onClick={onNew}><Plus size={16} aria-hidden="true" /> {t.newChat}</button>

        <div className="side-label">{t.history}</div>
        <nav className="history" aria-label={t.history}>
          {sorted.length === 0 && <p className="empty">{t.noHistory}</p>}
          {sorted.map((c) => (
            <div key={c.id} className={`hist-item ${c.id === activeId ? 'active' : ''}`}>
              <button type="button" className="hist-open" onClick={() => onSelect(c.id)} aria-current={c.id === activeId ? 'true' : undefined}>
                <MessageSquare size={14} aria-hidden="true" /> <span>{c.title || '…'}</span>
              </button>
              <button type="button" className="icon-btn del" onClick={() => onDelete(c.id)} aria-label={`${t.deleteChat}: ${c.title}`}>
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </div>
          ))}
        </nav>

        <div className="side-bottom">
          <div className="lang" role="group" aria-label={t.language}>
            <Languages size={15} aria-hidden="true" />
            <button type="button" className={lang === 'en' ? 'on' : ''} aria-pressed={lang === 'en'} onClick={() => onLang('en')}>English</button>
            <button type="button" className={lang === 'ta' ? 'on' : ''} aria-pressed={lang === 'ta'} onClick={() => onLang('ta')} lang="ta">தமிழ்</button>
          </div>
          <button type="button" className="side-link" onClick={onHelp}><HelpCircle size={15} aria-hidden="true" /> {t.help}</button>
        </div>
      </aside>
    </>
  );
}
