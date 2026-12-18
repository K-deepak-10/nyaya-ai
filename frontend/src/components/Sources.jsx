import React, { useState } from 'react';
import { BookOpen, ChevronDown, ChevronUp } from 'lucide-react';

function heading(s) {
  if (s.kind === 'section') return `${s.unit} ${s.number}`;
  if (s.kind === 'preamble') return 'Preamble';
  if (s.kind === 'outline') return s.number;
  return s.number; // schedules / appendices
}

export function pageText(s, t) {
  return s.page_start === s.page_end ? `${t.page} ${s.page_start}` : `${t.pages} ${s.page_start}–${s.page_end}`;
}

export default function Sources({ msgId, sources, open, onToggle, t }) {
  const [showAll, setShowAll] = useState(false);
  if (!sources?.length) return null;
  const shown = showAll ? sources : sources.slice(0, 4);
  return (
    <section className="sources" aria-label={t.sources}>
      <h3><BookOpen size={14} aria-hidden="true" /> {t.sources}</h3>
      <ol>
        {shown.map((s) => {
          const isOpen = open.has(s.id);
          return (
            <li key={s.id} id={`${msgId}-src-${s.id.slice(1)}`} className={s.cited ? 'cited' : ''}>
              <button type="button" className="src-head" aria-expanded={isOpen} onClick={() => onToggle(s.id)}>
                <span className="src-id">{s.id}</span>
                <span className="src-main">
                  <b>{s.act_short} · {heading(s)}</b>
                  {s.kind === 'section' && s.title ? <span className="src-title"> — {s.title}</span> : null}
                  {s.kind === 'outline' ? <span className="src-title"> — list of provisions</span> : null}
                  <span className="src-meta">
                    {pageText(s, t)}
                    {s.parts_total > 1 ? ` · part ${s.part_index}/${s.parts_total}` : ''}
                    {s.as_on ? ` · ${t.asOn} ${s.as_on}` : ''}
                    {s.cited ? <em className="badge">{t.cited}</em> : null}
                  </span>
                </span>
                {isOpen ? <ChevronUp size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
              </button>
              {isOpen && (
                <div className="src-body">
                  {s.chapter ? <p className="src-chapter">{s.chapter}</p> : null}
                  <pre className="passage" lang="en">{s.text}</pre>
                  {s.notes ? (
                    <p className="src-notes"><b>{t.amendmentNotes}:</b> {s.notes}</p>
                  ) : null}
                  <p className="src-file">{s.act} · {s.source_file}</p>
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {sources.length > 4 && (
        <button type="button" className="link-btn" onClick={() => setShowAll((v) => !v)}>
          {showAll ? t.showLess : t.showMore.replace('{n}', sources.length - 4)}
        </button>
      )}
    </section>
  );
}
