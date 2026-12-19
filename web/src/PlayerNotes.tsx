import {useEffect, useEffectEvent, useRef, useState} from 'react';
import {errorCode} from './api';
import {t} from './messages';

interface Notes {text: string; version: number}
export type RequestNotes = (signal: AbortSignal, update?: {text: string; expectedVersion: number}) => Promise<Notes>;
const limit = 10000;

/** The seat and game key own this draft. Polling and decision changes leave it alone. */
export function PlayerNotes({open, request}: {open: boolean; request: RequestNotes}) {
    const [saved, setSaved] = useState<Notes | null>(null);
    const [text, setText] = useState('');
    const [saving, setSaving] = useState(false);
    const [conflict, setConflict] = useState(false);
    const [error, setError] = useState('');
    const pending = useRef<AbortController | null>(null);
    const comparison = useRef<HTMLDivElement>(null);
    const dirty = saved !== null && text !== saved.text;

    function acceptNotes(notes: Notes) {
        setSaved(notes);
        setText(notes.text);
        setConflict(false);
        setError('');
    }

    async function load() {
        pending.current?.abort();
        const controller = new AbortController();
        pending.current = controller;
        setSaved(null);
        setError('');
        try {
            const notes = await request(controller.signal);
            if (!controller.signal.aborted) acceptNotes(notes);
        } catch {
            if (!controller.signal.aborted) setError(t('notes.loadError'));
        }
    }

    const refresh = useEffectEvent(() => {
        if (!dirty && !saving) void load();
    });
    useEffect(() => {if (open) refresh();}, [open]);
    useEffect(() => () => pending.current?.abort(), []);
    useEffect(() => {
        if (conflict) comparison.current?.scrollIntoView({block: 'nearest'});
    }, [conflict, saved]);
    useEffect(() => {
        if (!dirty) return;
        const warn = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener('beforeunload', warn);
        return () => window.removeEventListener('beforeunload', warn);
    }, [dirty]);

    async function save() {
        if (!saved || !dirty || saving) return;
        const controller = new AbortController();
        pending.current = controller;
        const {signal} = controller;
        setSaving(true);
        setError('');
        try {
            const result = await request(signal, {text, expectedVersion: saved.version});
            if (!signal.aborted) acceptNotes(result);
        } catch (failure) {
            // A lost reply may already have committed. Compare before offering another write.
            if (!signal.aborted && ['STALE_NOTES_VERSION', 'OUTCOME_UNKNOWN'].includes(errorCode(failure))) {
                const latest = await request(signal).catch(() => null);
                if (!signal.aborted && latest && latest.version !== saved.version) {
                    setSaved(latest);
                    setConflict(latest.text !== text);
                    return;
                }
            }
            if (!signal.aborted) setError(t('notes.saveError'));
        } finally {
            if (!signal.aborted) setSaving(false);
        }
    }

    if (!saved) return error ? <div className="button-row">
        <span role="alert">{error}</span>
        <button type="button" onClick={() => void load()}>{t('notes.retry')}</button>
    </div> : <span role="status">{t('notes.loading')}</span>;

    return <div className="player-notes">
        <label htmlFor="player-notes">{t('notes.label')}</label>
        <textarea id="player-notes" rows={4} maxLength={limit} value={text} readOnly={saving}
            autoComplete="off" placeholder={t('notes.placeholder')} onChange={event => {
                setText(event.target.value);
                if (event.target.value === saved.text) setConflict(false);
                setError('');
            }}/>
        <div className={conflict ? 'notes-actions notes-conflict' : 'notes-actions'} ref={comparison}>
            {conflict && <div className="notes-comparison">
                <strong role="alert">{t('notes.conflict')}</strong>
                <pre tabIndex={0}>{saved.text || t('notes.empty')}</pre>
            </div>}
            {error ? <span role="alert" className="error">{error}</span> :
                <span role="status" hidden={conflict && !saving}>{saving ? t('notes.saving') : dirty ? t('notes.dirty') :
                    saved.version > 0 && t('notes.saved')}</span>}
            {text.length >= limit - 200 && <small>{t('notes.remaining', {count: limit - text.length})}</small>}
            {conflict && <button type="button" className="secondary" disabled={saving}
                onClick={() => acceptNotes(saved)}>{t('notes.useSaved')}</button>}
            <button type="button" disabled={!dirty || saving}
                onClick={() => void save()}>{t(conflict ? 'notes.replace' : 'notes.save')}</button>
        </div>
    </div>;
}
