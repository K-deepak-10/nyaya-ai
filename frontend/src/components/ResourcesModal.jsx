import React, { useEffect, useRef } from 'react';
import { ExternalLink, Phone, X } from 'lucide-react';

export default function ResourcesModal({ data, onClose, t }) {
  const closeRef = useRef(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="res-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2 id="res-title">{t.help}</h2>
          <button ref={closeRef} type="button" className="icon-btn" onClick={onClose} aria-label={t.close}><X size={18} /></button>
        </header>
        <p className="note">{t.verifyNote}</p>
        {!data ? <p>…</p> : (
          <>
            <h3>{t.helplines}</h3>
            <ul className="res-list">
              {data.helplines.map((h) => (
                <li key={h.id}>
                  <a href={`tel:${h.number}`}><Phone size={14} aria-hidden="true" /> <b>{h.number}</b></a>
                  <span>{h.name}{h.note ? ` — ${h.note}` : ''}</span>
                </li>
              ))}
            </ul>
            <h3>{t.links}</h3>
            <ul className="res-list">
              {data.links.map((l) => (
                <li key={l.id}>
                  <a href={l.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={14} aria-hidden="true" /> {l.name}</a>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
