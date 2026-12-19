import {lazy, Suspense, useEffect, useRef, useState} from 'react';
import type {FormEvent} from 'react';
import {ApiError, errorCode, request, requestSnapshot} from './api';
import type {ApplicationConfig, CreatedGame, PlaytestVersion, Snapshot, PlanningQuote} from './api';
import {t} from './messages';
import {defaultVariants, migrateVariants, validVariants, Variants} from './Variants';
import {usePersonalTheme} from './preferences';
import {isUndoPolicy, useStoredSetting} from './preferences';
import {ChoiceButtons} from './DecisionControls';
import {HelpLink} from './HelpLink';
import {AppLogo} from './AppLogo';
import {HomeFooter, PublicIntro} from './PublicHome';
import {GameTable} from './GameTable';
import type {WritePlaytest} from './Playtest';
import {sendPlayerFeedback} from './feedbackSubmission';
import type {PurchaseQuote} from './GameTable';
import {MapSelectionProvider} from './map/MapSelection';
import {gameFavicon, setTurnFavicon} from './favicon';
import {startPolling} from './polling';
import {PlaytestOptIn, playtestSelection} from './PlaytestOptIn';
import {AutomatedOpponents} from './AutomatedOpponents';
import {useBotAutomation} from './ai/useBotAutomation';
import './app.css';

const HostedApp = lazy(() => import('./HostedApp'));

function ErrorMessage({code}: {code: string}) { return <p className="error" role="alert">{t(`error.${code}`)}</p>; }
function isAccessFailure(code: string) {
    return ['UNAUTHORIZED', 'GAME_MEMBERSHIP_REQUIRED', 'REGISTRATION_REQUIRED', 'EMAIL_NOT_VERIFIED', 'GAME_NOT_FOUND'].includes(code);
}

function CreateGame({automataVersion}: {automataVersion?: string}) {
    const [name, setName] = useState('');
    const [names, setNames] = useState('Alice\nBob\nCarol');
    const [botCount, setBotCount] = useState(0);
    const [pauseAfterPhase, setPauseAfterPhase] = useState(false);
    const humanNames = names.split('\n').map(value => value.trim()).filter(Boolean);
    const [undoPolicy, setUndoPolicy] = useStoredSetting('undo-policy', 'regular-turn', isUndoPolicy);
    const [variants, setVariants] = useStoredSetting('variants', defaultVariants, validVariants, migrateVariants);
    const [created, setCreated] = useState<CreatedGame | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    async function create(event: FormEvent<HTMLFormElement>) {
        event.preventDefault(); setBusy(true); setError('');
        try {
            setCreated(await request<CreatedGame>('/api/games', undefined, {
                name: name.trim(), players: humanNames, bots: Array.from({length: botCount}, () => ({})),
                pauseAfterPhase: botCount > 0 && pauseAfterPhase, options: variants, undoPolicy,
                ...playtestSelection(event.currentTarget),
            }));
        } catch (failure) { setError(errorCode(failure)); }
        finally { setBusy(false); }
    }
    return <main className="portal local-portal">
        <PublicIntro/>
        <section className="panel local-creation">
            {created ? <>
                <h2 className="created-game-name">{created.name}</h2>
                <h2>{t('links.title')}</h2><p className="muted">{t('links.description')}</p>
                <ul className="seat-links">{created.links.map(link => <li key={link.id}>
                    <strong>{link.name}</strong><a className="button" href={link.path} target="_blank" rel="noreferrer" aria-label={t('links.openFor').replace('{name}', link.name)}>{t('links.open')}</a>
                </li>)}</ul>
                <button className="secondary" onClick={() => setCreated(null)}>{t('links.new')}</button>
            </> : <form onSubmit={create}>
                <h2>{t('create.title')}</h2><p className="muted">{t('create.description')}</p>
                <label htmlFor="game-name">{t('create.gameName')}</label>
                <input id="game-name" value={name} onChange={event => setName(event.target.value)} maxLength={80} required disabled={busy}/>
                <label htmlFor="names">{t('create.players')}</label>
                <textarea id="names" rows={6} value={names} onChange={event => setNames(event.target.value)} required/>
                <AutomatedOpponents count={botCount} onChange={setBotCount}
                    pauseAfterPhase={pauseAfterPhase} onPauseAfterPhaseChange={setPauseAfterPhase} version={automataVersion} humanCount={humanNames.length} disabled={busy}/>
                <p className="muted small">{t('create.threeEpochs')}</p>
                <details className="creation-settings"><summary>{t('table.configuration')}</summary>
                <Variants value={variants} onChange={setVariants} disabled={busy}/>
                <p>{t('history.policy')} <HelpLink topic="history" label="Undo policies"/></p><ChoiceButtons label={t('history.policy')} id="undo-policy" value={undoPolicy} onChange={setUndoPolicy} disabled={busy}
                    choices={['regular-turn', 'competitive', 'friendly-turn', 'linear-game'].map(value => ({value, label: t(`undoPolicy.${value}`)}))}/>
                {undoPolicy === 'linear-game' && <p className="small">{t('history.linearDescription')}</p>}</details>
                <PlaytestOptIn humans={humanNames.length} bots={botCount} options={variants} disabled={busy}/>
                {error && <ErrorMessage code={error}/>}
                <button disabled={busy || humanNames.length < 1 || humanNames.length + botCount < 3 || humanNames.length + botCount > 6}>{t(busy ? 'status.working' : 'create.submit')}</button>
            </form>}
        </section>
        <HomeFooter publicInfo/>
    </main>;
}

function Game({id, token, pollInterval = 1000}: {id: string; token?: string; pollInterval?: number}) {
    const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
    const [connectionError, setConnectionError] = useState('');
    const [actionError, setActionError] = useState<ApiError | null>(null);
    const [busy, setBusy] = useState(false);
    const busyRef = useRef(false);
    const sequence = useRef(0);
    const etag = useRef<string>(undefined);
    const acceptedSnapshot = useRef<string>(undefined);
    const activityAt = useRef(0);
    const uncertainOperation = useRef<string | null>(null);
    const botRefresh = useRef<AbortController | null>(null);
    const path = `/api/games/${id}`;
    useEffect(() => () => {botRefresh.current?.abort(); ++sequence.current;}, [path, token]);

    function clearAuthorizedSnapshot(code: string) {
        ++sequence.current;
        etag.current = undefined;
        acceptedSnapshot.current = undefined;
        setTurnFavicon('waiting');
        setSnapshot(null);
        setConnectionError(code);
    }

    function acceptSnapshot(next: Snapshot) {
        const pending = uncertainOperation.current;
        if (pending && [next.submissionReceipts, next.planning?.receipts, next.abandonmentReceipts,
            next.agreementReceipts].some(receipts => receipts?.includes(pending))) {
            setActionError(new ApiError('OUTCOME_CONFIRMED'));
            uncertainOperation.current = null;
        }
        const content = JSON.stringify(next);
        if (content !== acceptedSnapshot.current) activityAt.current = Date.now();
        acceptedSnapshot.current = content;
        setTurnFavicon(gameFavicon(next));
        setSnapshot(next);
    }

    async function refreshForBots() {
        if (busyRef.current) return;
        botRefresh.current?.abort();
        const controller = new AbortController();
        botRefresh.current = controller;
        const current = ++sequence.current;
        try {
            const next = await requestSnapshot(path, token, undefined, controller.signal);
            if (controller.signal.aborted || current !== sequence.current || busyRef.current) return;
            etag.current = next.etag;
            if (next.snapshot) acceptSnapshot(next.snapshot);
        } finally {
            if (botRefresh.current === controller) botRefresh.current = null;
        }
    }
    const automation = useBotAutomation(snapshot, token, busyRef, refreshForBots);

    useEffect(() => {
        let active = true;
        let readSequence = 0;
        setTurnFavicon('waiting');
        const stop = startPolling({intervalMs: pollInterval, paused: () => busyRef.current, activityAt: () => activityAt.current,
            poll: async signal => {
                const current = ++sequence.current;
                readSequence = current;
                const next = await requestSnapshot(path, token, etag.current, signal);
                if (active && !signal.aborted && current === sequence.current) {
                    etag.current = next.etag;
                    if (next.snapshot) acceptSnapshot(next.snapshot);
                    setConnectionError('');
                }
            }, onError: failure => {
                if (active && readSequence === sequence.current) {
                    const code = errorCode(failure);
                    if (isAccessFailure(code)) clearAuthorizedSnapshot(code);
                    else setConnectionError(code);
                }
            }});
        return () => {active = false; stop(); setTurnFavicon('waiting');};
    }, [path, token, pollInterval]);

    async function mutate(endpoint: string, operation: Record<string, unknown>): Promise<Snapshot | null> {
        if (!snapshot || snapshot.viewerId === null || busyRef.current) return null;
        busyRef.current = true;
        const current = ++sequence.current;
        etag.current = undefined;
        const operationId = crypto.randomUUID();
        uncertainOperation.current = null;
        setBusy(true); setActionError(null);
        try {
            const send = (expectedRevision: number) => request<Snapshot>(`${path}/${endpoint}`, token, {
                expectedRevision, ...(['commands', 'plans', 'abandonment', 'agreements'].includes(endpoint) ? {operationId} : {}), ...operation,
            });
            const accepted = await send(snapshot.revision).catch(async failure => {
                if (endpoint !== 'plans' || errorCode(failure) !== 'STALE_REVISION') throw failure;
                const {snapshot: latest} = await requestSnapshot(path, token);
                if (current !== sequence.current || !latest || latest.status !== snapshot.status || latest.viewerId !== snapshot.viewerId ||
                    latest.game.turnNumber !== snapshot.game.turnNumber || latest.game.stage !== snapshot.game.stage) throw failure;
                acceptSnapshot(latest);
                // The original owner version and preview token still guard the same plan and consequences.
                return send(latest.revision);
            });
            if (current !== sequence.current) return null;
            acceptSnapshot(accepted);
            activityAt.current = Date.now();
            setConnectionError(''); return accepted;
        } catch (failure) {
            if (current !== sequence.current) return null;
            const code = errorCode(failure);
            if (isAccessFailure(code)) clearAuthorizedSnapshot(code);
            setActionError(failure instanceof ApiError ? failure : new ApiError(code));
            if (code === 'OUTCOME_UNKNOWN') uncertainOperation.current = operationId;
            if (endpoint === 'agreements' && !isAccessFailure(code) || ['STALE_REVISION', 'STALE_SUBMISSION', 'STALE_PLAN', 'STALE_PLAN_PREVIEW', 'OUTCOME_UNKNOWN'].includes(code)) {
                try {
                    const refreshed = await requestSnapshot(path, token);
                    if (current === sequence.current && refreshed.snapshot) acceptSnapshot(refreshed.snapshot);
                } catch (refreshFailure) {
                    const refreshCode = errorCode(refreshFailure);
                    if (isAccessFailure(refreshCode)) clearAuthorizedSnapshot(refreshCode);
                    else setConnectionError(refreshCode);
                }
            }
            return null;
        } finally { busyRef.current = false; setBusy(false); }
    }

    async function seatRequest<T>(signal: AbortSignal, operation: Promise<T>): Promise<T> {
        try {return await operation;}
        catch (failure) {
            if (!signal.aborted && isAccessFailure(errorCode(failure))) clearAuthorizedSnapshot(errorCode(failure));
            throw failure;
        }
    }

    const writePlaytest: WritePlaytest = async (signal, action) => {
        if (!snapshot?.playtest) return;
        const endpoint = `${path}/playtest`;
        if (action.kind === 'rematch') {
            const game = await seatRequest(signal, request<CreatedGame>(`${endpoint}/rematch`, token, {}, signal));
            if (!signal.aborted) window.location.assign(game.links[0].path);
            return;
        }
        try {
            const result = action.kind === 'respond'
                ? await seatRequest(signal, request<{version: PlaytestVersion}>(endpoint, token,
                    {revision: snapshot.revision, ...action.answer}, signal))
                : await seatRequest(signal, request<{withdrawn: true}>(`${endpoint}/withdraw`, token, {}, signal));
            if (signal.aborted) return;
            setSnapshot(current => current?.playtest
                ? {...current, playtest: 'version' in result ? result : null} : current);
        } finally {
            // Reconcile lost replies on the next poll. A read started before our write is obsolete.
            if (!signal.aborted) {
                etag.current = undefined;
                if (!busyRef.current) ++sequence.current;
            }
        }
    };

    if (!snapshot) return <main className="landing panel"><h1><AppLogo/></h1>{connectionError ? <ErrorMessage code={connectionError}/> : <p>{t('game.loading')}</p>}
        <a href="/play">{t('game.new')}</a></main>;
    return <MapSelectionProvider><GameTable writePlaytest={writePlaytest} writeAgreement={operation => mutate('agreements', operation).then(Boolean)}
        sendFeedback={(submission, signal) => seatRequest(signal, sendPlayerFeedback(path, token, submission, signal))}
        requestNotes={(signal, update) => seatRequest(signal, request(`${path}/notes`, token, update, signal))}
        botAutomation={automation} writeAbandonment={(operation, requestId) => mutate('abandonment', {operation, requestId}).then(Boolean)} loadRewindTargets={(revision, before) => request(`${path}/rewind-targets?expectedRevision=${revision}${before == null ? '' : `&before=${before}`}`, token)} snapshot={snapshot} busy={busy}
        writePlan={(operation, actions, previewToken, expectedVersion = snapshot.planning?.version ?? null) => mutate('plans', {operation, actions, previewToken, expectedVersion})}
        quotePlan={actions => request<PlanningQuote>(`${path}/plans/preview`, token, {expectedRevision: snapshot.revision, actions}, undefined, {readOnly: true})}
        submit={command => mutate('commands', {command, expectedSubmissionVersion: snapshot.submissionVersion ?? null}).then(Boolean)} editHistory={(fromEntry, lines) => mutate('history', {fromEntry, lines}).then(Boolean)} connectionError={connectionError} actionError={actionError}
        quotePurchase={amount => request<PurchaseQuote>(`${path}/quote-token-purchase`, token, {expectedRevision: snapshot.revision, amount}, undefined, {readOnly: true})}/></MapSelectionProvider>;
}

export function App() {
    usePersonalTheme();
    const [config, setConfig] = useState<ApplicationConfig | null>(null);
    const [error, setError] = useState('');
    useEffect(() => {
        void request<ApplicationConfig>('/api/config').then(setConfig).catch(failure => setError(errorCode(failure)));
    }, []);
    const match = /^\/games\/([0-9a-f-]+)\/?$/.exec(window.location.pathname);
    if (!config) return <main className="landing panel"><h1><AppLogo/></h1>{error ? <ErrorMessage code={error}/> : <p>{t('game.loading')}</p>}</main>;
    if (config.authMode === 'firebase') return <Suspense fallback={<main className="landing panel"><p>{t('game.loading')}</p></main>}><HostedApp config={config} game={match ? <Game id={match[1]} pollInterval={config.pollIntervalMs}/> : null}/></Suspense>;
    if (!match) return <CreateGame automataVersion={config.automataVersion}/>;
    const token = new URLSearchParams(window.location.hash.slice(1)).get('token');
    return token ? <Game id={match[1]} token={token}/> : <main className="landing panel"><h1><AppLogo/></h1><p role="alert">{t('game.missingToken')}</p><a href="/play">{t('game.new')}</a></main>;
}
