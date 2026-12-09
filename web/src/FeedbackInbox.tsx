import {useCallback, useEffect, useRef, useState} from 'react';
import type {HistoryEventView} from './api';
import {errorCode, request, requestBlob} from './api';
import {AccountControls} from './AccountControls';
import {AppLogo} from './AppLogo';
import {CapitalLabel} from './IdentityLabel';
import {provinceName} from './labels';
import {t} from './messages';
import {startPolling} from './polling';
import './feedbackInbox.css';

const inboxPath = '/api/admin/feedback';
const pollInterval = 30000;

interface FeedbackSummary {
    id: string; gameName: string; playerName: string; capital: string | null;
    turnNumber: number | null; stage: string; revision: number; createdAt: number;
    message: string; hasImage: boolean; reviewed: boolean;
}
interface FeedbackPage {waitingCount: number; reports: FeedbackSummary[]; nextCursor: string | null}
interface FeedbackDetail {
    summary: FeedbackSummary;
    gameLog: {history: string[]; events: HistoryEventView[]};
    imagePng: string | null;
}

function accessDenied(failure: unknown) {
    return ['UNAUTHORIZED', 'ADMIN_REQUIRED', 'EMAIL_NOT_VERIFIED', 'REGISTRATION_REQUIRED'].includes(errorCode(failure));
}
function failureMessage(failure: unknown) {
    if (accessDenied(failure)) return t('feedback.admin.denied');
    return t(errorCode(failure) === 'OUTCOME_UNKNOWN' ? 'error.OUTCOME_UNKNOWN' :
        errorCode(failure) === 'NETWORK' ? 'error.NETWORK' : 'error.SERVER');
}

export function FeedbackInboxLink() {
    const [count, setCount] = useState<number | null>(null);
    const [unavailable, setUnavailable] = useState(false);
    useEffect(() => startPolling({
        intervalMs: pollInterval, backgroundIntervalMs: pollInterval, paused: () => document.hidden,
        poll: async signal => {
            const result = await request<{waitingCount: number}>(inboxPath + '/count', undefined, undefined, signal);
            if (!signal.aborted) {setCount(result.waitingCount); setUnavailable(false);}
        },
        onError: () => {setCount(null); setUnavailable(true);},
    }), []);
    const description = count === null ? t('feedback.admin.countUnknown') : t('feedback.admin.waitingCount', {count});
    return <a className="feedback-inbox-link" href="?feedback=1" title={description}>
        {t('feedback.admin.link')}{count !== null && count > 0 && <strong aria-hidden="true">{count}</strong>}
        {unavailable && <span aria-hidden="true">?</span>}
        <span className="sr-only">{description}</span>
    </a>;
}

function ReportIdentity({report}: {report: FeedbackSummary}) {
    return <>{report.playerName}{report.capital && <> · <CapitalLabel capital={report.capital}>{provinceName(report.capital)}</CapitalLabel></>}</>;
}

function ReportDetail({report, reviewed, onError}: {
    report: FeedbackSummary; reviewed: () => void; onError: (failure: unknown) => void;
}) {
    const [detail, setDetail] = useState<FeedbackDetail | null>(null);
    const [retry, setRetry] = useState(0);
    const [error, setError] = useState('');
    const [operation, setOperation] = useState<'download' | 'review' | null>(null);
    const pending = useRef<AbortController | null>(null);
    const path = inboxPath + '/' + encodeURIComponent(report.id);
    useEffect(() => {
        const controller = new AbortController();
        setError('');
        void request<FeedbackDetail>(path, undefined, undefined, controller.signal)
            .then(result => {if (!controller.signal.aborted) setDetail(result);})
            .catch(failure => {
                if (!controller.signal.aborted) {setError(failureMessage(failure)); onError(failure);}
            });
        return () => {controller.abort(); pending.current?.abort();};
    }, [path, retry, onError]);

    async function act(action: 'download' | 'review') {
        if (pending.current) return;
        const controller = new AbortController();
        pending.current = controller;
        setOperation(action); setError('');
        try {
            if (action === 'review') {
                await request(path + '/review', undefined, {}, controller.signal);
                if (!controller.signal.aborted) {
                    setDetail(current => current && {...current, summary: {...current.summary, reviewed: true}});
                    reviewed();
                }
            } else {
                const blob = await requestBlob(path + '/download', controller.signal);
                if (controller.signal.aborted) return;
                const url = URL.createObjectURL(blob);
                const link = document.createElement('a');
                link.href = url; link.download = 'feedback-' + report.id + '.zip';
                link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
            }
        } catch (failure) {
            if (!controller.signal.aborted) {setError(failureMessage(failure)); onError(failure);}
        } finally {
            if (!controller.signal.aborted) {pending.current = null; setOperation(null);}
        }
    }
    return <article className="feedback-detail">
        <header><h2>{report.gameName}</h2>
            <p><ReportIdentity report={report}/>{report.turnNumber !== null && <> · {t('game.turn')} {report.turnNumber}</>} · {t('stage.' + report.stage)}</p>
            <p className="muted small">{new Date(report.createdAt).toLocaleString()} · {t('game.revision')} {report.revision}</p></header>
        <div className="button-row"><button type="button" disabled={operation !== null}
            onClick={() => {void act('download');}}>{t('feedback.admin.download')}</button>
            {report.reviewed || detail?.summary.reviewed ? <strong>{t('feedback.admin.reviewed')}</strong>
                : <button className="secondary" type="button" disabled={operation !== null}
                    onClick={() => {void act('review');}}>{t('feedback.admin.mark')}</button>}</div>
        {error && <p className="error" role="alert">{error}</p>}
        <h3>{t('feedback.admin.message')}</h3><p className="feedback-message">{report.message}</p>
        {!detail && (error ? <button type="button" className="secondary" onClick={() => setRetry(n => n + 1)}>{t('hosted.retry')}</button>
            : <p role="status">{t('hosted.loading')}</p>)}
        {detail?.imagePng && <><h3>{t('feedback.admin.attachment')}</h3>
            <img className="feedback-image" src={'data:image/png;base64,' + detail.imagePng} alt={t('feedback.admin.screenshot')}/></>}
        {detail && <details className="feedback-log"><summary>{t('feedback.admin.log')}</summary>
            {detail.gameLog.history.length ? <pre>{detail.gameLog.history.join('\n')}</pre> : <p>{t('feedback.admin.noLog')}</p>}
        </details>}
    </article>;
}

export function FeedbackInbox() {
    const [filter, setFilter] = useState('waiting');
    const [cursors, setCursors] = useState<string[]>([]);
    const cursor = cursors[cursors.length - 1];
    const [page, setPage] = useState<FeedbackPage | null>(null);
    const [selectedId, setSelectedId] = useState<string | null>(null);
    const [refresh, setRefresh] = useState(0);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [denied, setDenied] = useState(false);
    const checkAccess = useCallback((failure: unknown) => {
        if (accessDenied(failure)) {setDenied(true); setPage(null); setNotice('');}
    }, []);
    useEffect(() => {
        if (denied) return;
        const query = new URLSearchParams({status: filter, limit: '20'});
        if (cursor) query.set('after', cursor);
        return startPolling({
            intervalMs: pollInterval, backgroundIntervalMs: pollInterval, paused: () => document.hidden,
            poll: async signal => {
                const next = await request<FeedbackPage>(inboxPath + '?' + query, undefined, undefined, signal);
                if (!signal.aborted) {
                    setPage(next); setError('');
                    setSelectedId(id => next.reports.some(report => report.id === id) ? id : next.reports[0]?.id ?? null);
                }
            },
            onError: failure => {checkAccess(failure); setError(failureMessage(failure));},
        });
    }, [filter, cursor, refresh, denied, checkAccess]);

    function changePage(next: string[]) {
        setCursors(next); setPage(null); setSelectedId(null); setError(''); setNotice('');
    }
    const nextCursor = page?.nextCursor;
    const selected = page?.reports.find(report => report.id === selectedId) ?? page?.reports[0];
    function finishReview() {
        if (!selected) return;
        setNotice(t('feedback.admin.receipt', {player: selected.playerName}));
        setRefresh(n => n + 1);
    }
    return <main className="portal feedback-portal"><header className="portal-header">
        <div><p className="eyebrow"><AppLogo/></p><h1>{t('feedback.admin.inbox')}</h1></div><AccountControls/>
    </header>
    {denied ? <p className="error" role="alert">{t('feedback.admin.denied')}</p> : <>
        <div className="feedback-queue-bar">
            <span>{page && t('feedback.admin.waitingCount', {count: page.waitingCount})}</span>
            <label>{t('feedback.admin.filter')} <select value={filter} onChange={event => {
                changePage([]); setFilter(event.target.value);
            }}><option value="waiting">{t('feedback.admin.waiting')}</option><option value="all">{t('feedback.admin.all')}</option></select></label>
        </div>
        {error && <p className="error" role="alert">{error} <button className="secondary" type="button"
            onClick={() => setRefresh(n => n + 1)}>{t('hosted.retry')}</button></p>}
        {notice && <p role="status">{notice}</p>}
        {!page && !error && <p role="status">{t('hosted.loading')}</p>}
        {page && <div className="feedback-inbox panel"><section className="feedback-list" aria-label={t('feedback.admin.inbox')}>
            {page.reports.length === 0 && <p>{t(filter === 'waiting' ? 'feedback.admin.clear' : 'feedback.admin.empty')}</p>}
            {page.reports.map(report => <button className="feedback-row" type="button" key={report.id}
                aria-current={selected?.id === report.id ? 'true' : undefined}
                onClick={() => {setSelectedId(report.id); setNotice('');}}>
                <strong><ReportIdentity report={report}/></strong>
                <span className="feedback-excerpt">{report.message}</span>
                <small>{new Date(report.createdAt).toLocaleDateString()} · {t(report.reviewed ? 'feedback.admin.reviewed' : 'feedback.admin.waiting')}</small>
            </button>)}
            {(cursor || nextCursor) && <div className="feedback-pages">
                {cursor && <button type="button" className="secondary" onClick={() => changePage(cursors.slice(0, -1))}>{t('feedback.admin.previous')}</button>}
                {nextCursor && <button type="button" className="secondary" onClick={() => changePage([...cursors, nextCursor])}>{t('hosted.next-page')}</button>}
            </div>}
        </section>
        {selected && <ReportDetail key={selected.id} report={selected} reviewed={finishReview} onError={checkAccess}/>}
        </div>}
    </>}
    </main>;
}
