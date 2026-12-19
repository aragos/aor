import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import type {Snapshot} from './api';
import {errorCode} from './api';
import {CardInspectionDialog} from './CardInspectionDialog';
import {FeedbackCrop} from './FeedbackCrop';
import {captureTable, cropPng} from './feedbackCapture';
import {PlayerLabel} from './IdentityLabel';
import {t} from './messages';
import type {SendPlayerFeedback} from './feedbackSubmission';
import {TableIcon} from './TableIcon';
import './feedback.css';

export function PlayerFeedback({snapshot, send}: {snapshot: Snapshot; send: SendPlayerFeedback}) {
    const [opened, setOpened] = useState<Snapshot | null>(null);
    const [sent, setSent] = useState(false);
    useEffect(() => {
        if (!sent) return;
        const timer = window.setTimeout(() => setSent(false), 6000);
        return () => window.clearTimeout(timer);
    }, [sent]);
    return <>
        <button type="button" className="feedback-entry" title={t('feedback.title')}
            aria-label={t('feedback.title')} aria-haspopup="dialog" onClick={() => {setSent(false); setOpened(snapshot);}}>
            <TableIcon kind="feedback"/>
        </button>
        {opened && <FeedbackForm snapshot={opened} send={send} cancel={() => setOpened(null)}
            accepted={() => {setOpened(null); setSent(true);}}/>}
        {sent && <div className="feedback-receipt" role="status">{t('feedback.sent')}</div>}
    </>;
}

function FeedbackForm({snapshot, send, cancel, accepted}: {
    snapshot: Snapshot; send: SendPlayerFeedback; cancel: () => void; accepted: () => void;
}) {
    const [message, setMessage] = useState('');
    const [image, setImage] = useState<string | null>(null);
    const [capture, setCapture] = useState<HTMLCanvasElement | null>(null);
    const [capturing, setCapturing] = useState(false);
    const [sending, setSending] = useState(false);
    const [uncertain, setUncertain] = useState(false);
    const [error, setError] = useState('');
    const [operationId] = useState(() => crypto.randomUUID());
    const active = useRef(false);
    const pending = useRef<AbortController | null>(null);
    useEffect(() => {
        active.current = true;
        return () => {active.current = false; pending.current?.abort();};
    }, []);
    const locked = sending || uncertain;

    const selecting = capturing || capture !== null;
    const selectButton = useRef<HTMLButtonElement>(null);
    const wasSelecting = useRef(false);
    useLayoutEffect(() => {
        if (wasSelecting.current && !selecting) selectButton.current?.focus({preventScroll: true});
        wasSelecting.current = selecting;
    }, [selecting]);

    async function chooseImage() {
        setError('');
        setCapturing(true);
        try {
            const pixels = await captureTable();
            if (active.current) setCapture(pixels);
        } catch {
            if (active.current) setError(t('feedback.captureError'));
        } finally {
            if (active.current) setCapturing(false);
        }
    }

    async function submit() {
        if (!message.trim() || pending.current) return;
        const controller = new AbortController();
        pending.current = controller;
        setSending(true);
        setError('');
        try {
            await send({operationId, revision: snapshot.revision, message: message.trim(),
                ...(image ? {imagePng: image.slice('data:image/png;base64,'.length)} : {})}, controller.signal);
            if (active.current) accepted();
        } catch (failure) {
            if (!active.current) return;
            const code = errorCode(failure);
            if (code === 'OUTCOME_UNKNOWN') {
                setUncertain(true);
                setError(t('feedback.unknown'));
            } else {
                const key = `error.${code}`;
                setError(t(key) === key ? t('error.SERVER') : t(key));
            }
        } finally {
            pending.current = null;
            if (active.current) setSending(false);
        }
    }

    return <>
        <CardInspectionDialog label={t('feedback.title')}
            className={selecting ? 'feedback-dialog selecting' : 'feedback-dialog'}
            close={() => {if (!sending && !selecting) cancel();}}>
            <form onSubmit={event => {event.preventDefault(); void submit();}}>
                <div className="feedback-body">
                    <h2>{t('feedback.title')}</h2>
                    <p className="feedback-meta">{snapshot.viewerId && <PlayerLabel snapshot={snapshot} id={snapshot.viewerId}/>}
                        {snapshot.game.turnNumber !== null && ` · ${t('game.turn')} ${snapshot.game.turnNumber}`} · {t(`stage.${snapshot.game.stage}`)}</p>
                    <label htmlFor="feedback-message">{t('feedback.message')}</label>
                    <textarea id="feedback-message" maxLength={4000} rows={3} required readOnly={locked}
                        value={message} onChange={event => setMessage(event.target.value)} placeholder={t('feedback.placeholder')}/>
                    <details className="player-feedback-log"><summary><strong>{t('feedback.log')}</strong><small>{t('feedback.scope')}</small></summary>
                        <pre>{snapshot.history.join('\n') || t('feedback.emptyLog')}</pre></details>
                    <p className="feedback-image-label"><strong>{t('feedback.image')}</strong> <small>{t('feedback.optional')}</small></p>
                    <div className="feedback-attachment">
                        {image && <img src={image} alt={t('feedback.preview')}/>}
                        <div><button ref={selectButton} type="button" className={image ? 'feedback-link' : 'secondary'}
                            disabled={locked || capturing} onClick={() => void chooseImage()}>
                            {t(image ? 'feedback.reselect' : 'feedback.select')}</button>
                            {image && <button type="button" className="feedback-link" disabled={locked || capturing}
                                onClick={() => setImage(null)}>{t('feedback.remove')}</button>}</div>
                    </div>
                    {error && <p role="alert" className="error">{error}</p>}
                </div>
                <footer className="feedback-footer"><p>{t('feedback.disclosure')}</p>
                    <div className="feedback-buttons"><button type="button" className="secondary" disabled={sending} onClick={cancel}>{t('action.cancel')}</button>
                        <button type="submit" disabled={!message.trim() || capturing || sending}>
                            {t(sending ? 'feedback.sending' : uncertain ? 'feedback.retry' : 'feedback.send')}</button></div>
                </footer>
            </form>
        </CardInspectionDialog>
        {capture && <FeedbackCrop capture={capture} cancel={() => setCapture(null)} select={area => {
            try {setImage(cropPng(capture, area));}
            catch {setError(t('feedback.captureError'));}
            setCapture(null);
        }}/>}
    </>;
}
