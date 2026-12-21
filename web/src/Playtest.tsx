import {useEffect, useRef, useState} from 'react';
import {errorCode} from './api';
import type {Snapshot} from './api';
import {CardInspectionDialog} from './CardInspectionDialog';
import {FinalScores} from './FullGamePanels';
import {t} from './messages';
import './playtest.css';

const ratings = [1, 2, 3, 4, 5] as const;
type Rating = typeof ratings[number];
type PlaytestAction =
    | {kind: 'respond'; answer: {skip: true} | {skip: false; difficulty: Rating; comment: string}}
    | {kind: 'withdraw' | 'rematch'};
export type WritePlaytest = (signal: AbortSignal, action: PlaytestAction) => Promise<void>;

function playtestError(failure: unknown, action: PlaytestAction) {
    const code = errorCode(failure);
    if (code === 'OUTCOME_UNKNOWN' && action.kind === 'rematch') return t('playtest.retryRematch');
    if (code === 'GAME_CREATION_FORBIDDEN') return t('hosted.an-administrator-needs-to-approve');
    if (['PLAYTEST_UNAVAILABLE', 'STALE_REVISION', 'OUTCOME_UNKNOWN'].includes(code)) return t(`error.${code}`);
    return t('playtest.failed');
}

function usePlaytestAction(write?: WritePlaytest, revealed = false) {
    const pending = useRef<AbortController | null>(null);
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<{message: string; rematch: boolean}>();
    // A poll can reveal the version after an uncertain write. Retire errors from the old form.
    const error = problem?.rematch === revealed ? problem.message : '';
    useEffect(() => () => pending.current?.abort(), []);
    async function act(action: PlaytestAction) {
        if (!write || pending.current) return;
        const controller = new AbortController();
        pending.current = controller;
        setBusy(true);
        setProblem(undefined);
        try {
            await write(controller.signal, action);
        } catch (failure) {
            if (controller.signal.aborted) return;
            setProblem({message: playtestError(failure, action), rematch: action.kind === 'rematch'});
        } finally {
            pending.current = null;
            if (!controller.signal.aborted) setBusy(false);
        }
    }
    return {busy, act, error};
}

function Withdraw({busy, act}: ReturnType<typeof usePlaytestAction>) {
    return <details className="playtest-withdraw">
        <summary>{t('playtest.leave')}</summary>
        <p>{t('playtest.leaveEffect')}</p>
        <button type="button" disabled={busy} className="secondary"
            onClick={() => void act({kind: 'withdraw'})}>{t('playtest.confirmLeave')}</button>
    </details>;
}

export function PlaytestOptions({write}: {write: WritePlaytest}) {
    const action = usePlaytestAction(write);
    return <section className="playtest-options">
        <strong>{t('playtest.active')}</strong>
        <Withdraw {...action}/>
        {action.error && <p role="alert" className="error">{action.error}</p>}
    </section>;
}

/** Keep the survey draft with its private seat while the player closes and reopens the results. */
export function GameResults({snapshot, write}: {snapshot: Snapshot; write?: WritePlaytest}) {
    const finished = snapshot.game.stage === 'FINISHED';
    const [view, setView] = useState<'scores' | 'playtest' | null>(finished ? 'scores' : 'playtest');
    const version = snapshot.playtest?.version;
    const survey = !!write && !version;
    const action = usePlaytestAction(write, !!version);
    const {act, busy, error} = action;
    const [difficulty, setDifficulty] = useState<Rating>();
    const [comment, setComment] = useState('');
    const reveal = useRef<HTMLHeadingElement>(null);
    const previous = useRef(version);
    useEffect(() => {
        if (version && !previous.current) reveal.current?.focus();
        previous.current = version;
        if (!survey) {
            setComment('');
            setDifficulty(undefined);
        }
    }, [version, survey]);
    const playtestTitle = t(version ? 'playtest.title' : 'playtest.feedback');
    const showScores = finished && (view === 'scores' || !write);
    const close = () => setView(null);
    const dialog = view && <CardInspectionDialog label={showScores ? t('game.finalScores') : playtestTitle}
        close={close} className="final-scores-dialog">
        <button type="button" className="close-detail" aria-label={t('table.close')} onClick={close}>×</button>
        {showScores ? <FinalScores snapshot={snapshot}/> : <h2>{playtestTitle}</h2>}
        {write && snapshot.playtest && <section className="playtest-results" data-html2canvas-ignore aria-busy={busy}>
            {version ? <>
                <h3 tabIndex={-1} ref={reveal}>{t(`playtest.version.${version}`)}</h3>
                <p>{t('playtest.rematchScope')}</p>
                <button type="button" disabled={busy} onClick={() => void act({kind: 'rematch'})}>
                    {t('playtest.rematch')}
                </button>
            </> : <>
                <h3>{t('playtest.question')}</h3>
                <form onSubmit={event => {
                    event.preventDefault();
                    if (difficulty) void act({kind: 'respond', answer: {skip: false, difficulty, comment: comment.trim()}});
                }}>
                    <fieldset disabled={busy}>
                        <legend>{t('playtest.difficulty')}</legend>
                        <div className="playtest-ratings">{ratings.map(rating =>
                            <label key={rating}><input type="radio" name="difficulty" value={rating}
                                checked={difficulty === rating} required onChange={() => setDifficulty(rating)}/>
                                {t(`playtest.rating.${rating}`)}
                            </label>)}</div>
                    </fieldset>
                    <label htmlFor="playtest-comment">{t('playtest.comment')}</label>
                    <textarea id="playtest-comment" rows={2} maxLength={2000} autoComplete="off"
                        value={comment} onChange={event => setComment(event.target.value)} disabled={busy}
                        placeholder={t('playtest.commentHint')}/>
                    <p className="muted">{t('playtest.disclosure')}</p>
                    <div className="button-row">
                        <button type="submit" disabled={busy || !difficulty}>{t('playtest.submit')}</button>
                        <button type="button" className="secondary" disabled={busy}
                            onClick={() => void act({kind: 'respond', answer: {skip: true}})}>{t('playtest.skip')}</button>
                    </div>
                </form>
                <Withdraw {...action}/>
            </>}
            {busy && <p role="status">{t('hosted.working')}</p>}
            {error && <p role="alert" className="error">{error}</p>}
        </section>}
    </CardInspectionDialog>;
    return <>
        <div className="result-controls">
            {finished && <button type="button" className="secondary final-scores-toggle" aria-haspopup="dialog"
                onClick={() => setView('scores')}>{t('game.finalScores')}</button>}
            {write && <button type="button" className="secondary" aria-haspopup="dialog"
                onClick={() => setView('playtest')}>{playtestTitle}</button>}
        </div>
        {dialog}
    </>;
}
