import React, { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { AlertTriangle, Check, Copy, Info, Phone, RefreshCw, ShieldCheck } from 'lucide-react';
import { errorText } from '../i18n.js';
import { linkCitations, normalizeMarkdown } from '../markdown.js';
import Sources from './Sources.jsx';

async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch {
      ok = false;
    }
    document.body.removeChild(ta);
    return ok;
  }
}

export default function Message({ msg, t, lang, onRetry }) {
  const [copied, setCopied] = useState(false);
  const [open, setOpen] = useState(() => new Set());

  const markdown = useMemo(
    () => (msg.answer ? linkCitations(normalizeMarkdown(msg.answer)) : ''),
    [msg.answer],
  );

  if (msg.role === 'user') {
    return (
      <article className="msg user" aria-label={t.you}>
        <div className="bubble">{msg.display || msg.content}</div>
      </article>
    );
  }

  if (msg.error) {
    return (
      <article className="msg assistant">
        <div className="error-card" role="alert">
          <AlertTriangle size={18} aria-hidden="true" />
          <div>
            <p>{errorText(lang, msg.error.code)}</p>
            {msg.retryText && (
              <button type="button" className="retry" onClick={() => onRetry(msg)}>
                <RefreshCw size={14} aria-hidden="true" /> {t.retry}
              </button>
            )}
          </div>
        </div>
      </article>
    );
  }

  const status = msg.retrieval?.status;
  const toggle = (id) =>
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  const onCite = (n) => {
    setOpen((prev) => new Set(prev).add(`S${n}`));
    requestAnimationFrame(() => document.getElementById(`${msg.id}-src-${n}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }));
  };

  const copy = async () => {
    const list = (msg.sources || []).filter((s) => s.cited).map((s) => `${s.id}: ${s.label}`);
    const text = list.length ? `${msg.answer}\n\n${t.sources}:\n${list.join('\n')}` : msg.answer;
    if (await copyToClipboard(text)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    }
  };

  const banner =
    status === 'strong' ? { cls: 'ok', icon: <ShieldCheck size={15} aria-hidden="true" />, text: t.bannerStrong }
    : status === 'weak' ? { cls: 'warn', icon: <Info size={15} aria-hidden="true" />, text: t.bannerWeak }
    : { cls: 'none', icon: <AlertTriangle size={15} aria-hidden="true" />, text: t.bannerNone };

  return (
    <article className="msg assistant">
      <div className="answer">
        {status && (
          <p className={`banner ${banner.cls}`}>
            {banner.icon} <span>{banner.text}</span>
          </p>
        )}
        {msg.retrieval?.unavailable_laws?.length > 0 && (
          <p className="banner warn">
            <Info size={15} aria-hidden="true" /> <span>{t.unavailableLaw} {msg.retrieval.unavailable_laws.join('; ')}</span>
          </p>
        )}

        <div className="msg-text" lang={msg.language || lang}>
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              a({ href, children }) {
                const m = /^#cite-(\d+)$/.exec(href || '');
                if (m) {
                  return (
                    <button type="button" className="cite" onClick={() => onCite(m[1])} aria-label={`Source ${m[1]}`}>
                      {children}
                    </button>
                  );
                }
                return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
              },
              table: ({ children }) => <div className="table-wrap"><table>{children}</table></div>,
            }}
          >
            {markdown}
          </ReactMarkdown>
        </div>

        {msg.unverified?.length > 0 && (
          <p className="banner warn">
            <AlertTriangle size={15} aria-hidden="true" /> <span>{t.unverified} <b>{msg.unverified.join(', ')}</b></span>
          </p>
        )}

        {msg.emergency && (
          <div className="emergency" role="note">
            <h3><Phone size={15} aria-hidden="true" /> {t.emergencyTitle}</h3>
            <p>{t.emergencyCall}</p>
            <ul>
              {msg.emergency.helplines.map((h) => (
                <li key={h.id}><a href={`tel:${h.number}`}><b>{h.number}</b></a> {h.name}</li>
              ))}
            </ul>
          </div>
        )}

        <Sources msgId={msg.id} sources={msg.sources} open={open} onToggle={toggle} t={t} />

        <div className="actions">
          <button type="button" onClick={copy} aria-label={t.copy}>
            {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
            {copied ? t.copied : t.copy}
          </button>
        </div>
      </div>
    </article>
  );
}
