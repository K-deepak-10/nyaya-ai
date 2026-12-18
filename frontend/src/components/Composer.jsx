import React, { useEffect, useRef } from 'react';
import { SendHorizontal, Square } from 'lucide-react';

export const MAX_CHARS = 2000;

export default function Composer({ value, onChange, onSend, onStop, loading, t }) {
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [value]);

  const submit = () => {
    if (!loading && value.trim()) onSend(value);
  };

  return (
    <div className="composer-wrap">
      <div className="composer">
        <textarea
          ref={ref}
          rows={1}
          value={value}
          maxLength={MAX_CHARS}
          placeholder={t.placeholder}
          aria-label={t.placeholder}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            // never send while a Tamil / IME composition is in progress
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
        />
        {loading ? (
          <button type="button" className="send stop" onClick={onStop} aria-label={t.stop}>
            <Square size={16} aria-hidden="true" />
          </button>
        ) : (
          <button type="button" className="send" onClick={submit} disabled={!value.trim()} aria-label={t.send}>
            <SendHorizontal size={18} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="composer-foot">
        <span>{t.disclaimerShort}</span>
        {value.length > 1500 && <span className="counter">{MAX_CHARS - value.length} {t.charsLeft}</span>}
      </div>
    </div>
  );
}
