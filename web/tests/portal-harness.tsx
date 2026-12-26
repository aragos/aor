import {createRoot} from 'react-dom/client';
import {StrictMode} from 'react';
import {Dashboard} from '../src/HostedApp';
import {AccountContext} from '../src/AccountControls';
import type {Account, GameSummary} from '../src/api';
import '../src/app.css';

declare global {
    interface Window {
        portalHasTurn: boolean;
        portalRequests: {path: string; body?: unknown}[];
        portalLogGate?: Promise<void>;
    }
}
const me: Account = {id: 'uid-alice', handle: 'alice', admin: new URLSearchParams(location.search).get('admin') !== 'false', mayCreateGames: true};
const bob = {...me, id: 'uid-bob', handle: 'bob', admin: false, mayCreateGames: false};
const carol = {...bob, id: 'uid-carol', handle: 'carol'};
const games: GameSummary[] = ['MY_MOVE', 'ONGOING', 'FINISHED'].map((status, index) => ({
    id: `00000000-0000-0000-0000-00000000000${index}`, revision: 4, createdAt: Date.now(),
    name: ['Friday Renaissance', 'Mediterranean traders', 'Spring campaign'][index],
    status: status as GameSummary['status'], stage: index === 2 ? 'FINISHED' : 'EXPANSION',
    players: [me, bob, carol].map(player => ({id: player.id, name: `@${player.handle}`})), myMove: index === 0,
    actionPlayers: index === 0 ? [me.id, carol.id] : index === 1 ? [bob.id] : [],
}));
const otherGames: GameSummary[] = games.map((game, index) => ({
    ...game, id: `10000000-0000-0000-0000-00000000000${index}`,
    name: ['Eastern trade routes', 'Atlantic merchants', 'Last winter'][index],
    status: index === 2 ? 'FINISHED' : 'ONGOING', myMove: false,
    players: [bob, carol].map(player => ({id: player.id, name: `@${player.handle}`})),
    actionPlayers: index === 2 ? [] : [bob.id],
}));
const logs = ['2026-12-23', '2026-12-26', '2026-12-27'].map((day, index) => ({
    id: games[index].id, createdAt: Date.parse(day),
    bots: {p2: {difficulty: 'HARD', policyVersion: 'aor-hard-2026-12-19-1'}},
}));
const feedback = Array.from({length: 21}, (_, index) => ({
    id: 'report-' + index, gameId: games[0].id, gameName: games[0].name,
    playerId: bob.id, playerName: '@bob', capital: 'venice', turnNumber: 1, stage: 'EXPANSION', revision: 10,
    createdAt: Date.UTC(2026, 0, 1) - index * 60000, message: 'Milan placement preview ' + index,
    hasImage: index === 0, reviewed: index > 0,
}));
const feedbackPng = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=';
window.portalRequests = [];
window.portalHasTurn = true;
const nativeFetch = window.fetch.bind(window);
window.fetch = async (input, init) => {
    if (input === '/api/playtests/eligibility' || String(input).startsWith('blob:')) return nativeFetch(input, init);
    const path = String(input);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    window.portalRequests.push({path, body});
    let result: unknown;
    if (path === '/api/games' && init?.method === 'POST') {
        return new Response(JSON.stringify({code: 'STORAGE_UNAVAILABLE'}), {status: 503});
    }
    if (path.startsWith('/api/players?q=')) {
        const query = new URL(path, location.origin).searchParams.get('q') ?? '';
        result = [bob, carol].filter(player => player.handle.includes(query));
    } else if (path.startsWith('/api/admin/logs?')) {
        if (!me.admin) throw new Error('Regular player requested game logs');
        await window.portalLogGate;
        const params = new URL(path, location.origin).searchParams;
        const matches = logs.filter(log => {
            const day = new Date(log.createdAt).toISOString().slice(0, 10);
            return day >= (params.get('createdFrom') ?? '') && day <= (params.get('createdThrough') ?? '9999-12-31');
        });
        // Keep pages small to exercise the browser's cursor loop.
        const start = matches.findIndex(log => log.id === params.get('after')) + 1;
        if (params.has('after') && start === 0) throw new Error('Log cursor outside the selected dates');
        result = {games: matches.slice(start, start + 1), nextCursor: start + 1 < matches.length ? matches[start].id : null};
    } else if (path.startsWith('/api/admin/feedback')) {
        if (!me.admin) throw new Error('Regular player requested admin feedback');
        const url = new URL(path, location.origin);
        const suffix = url.pathname.slice('/api/admin/feedback'.length);
        const waitingCount = feedback.filter(report => !report.reviewed).length;
        if (suffix === '/count') result = {waitingCount};
        else if (!suffix) {
            const reports = url.searchParams.get('status') === 'waiting' ? feedback.filter(report => !report.reviewed) : feedback;
            const start = reports.findIndex(report => report.id === url.searchParams.get('after')) + 1;
            const limit = Number(url.searchParams.get('limit'));
            const items = reports.slice(start, start + limit);
            result = {waitingCount, reports: items, nextCursor: reports.length > start + limit ? items.at(-1)?.id : null};
        } else {
            const [,id,action] = suffix.split('/');
            const report = feedback.find(item => item.id === id);
            if (!report) throw new Error('Unknown report');
            if (action === 'download') return new Response('ZIP fixture', {headers: {'Content-Type': 'application/zip'}});
            if (action === 'review' && init?.method === 'POST') {report.reviewed = true; result = {reviewed: true};}
            else result = {summary: report, imagePng: report.hasImage ? feedbackPng : null,
                gameLog: {history: ['visible game entry'], events: []}};
        }
    } else if (path === '/api/admin/players') result = [me, bob, carol];
    else if (path.endsWith('/creation')) result = {...bob, mayCreateGames: true};
    else if (path.startsWith('/api/games?') || path.startsWith('/api/admin/games?')) {
        const params = new URL(path, location.origin).searchParams;
        const filter = params.get('status');
        const listed = path.startsWith('/api/admin') ? [...games, ...otherGames] : params.get('scope') === 'other' ? otherGames : games;
        result = {games: filter === 'my-move' && !window.portalHasTurn ? [] : listed.filter(game => filter === 'all' || filter === 'ongoing' && ['MY_MOVE', 'ONGOING'].includes(game.status) || game.status.toLowerCase().replace(/_/g, '-') === filter), nextCursor: null};
    } else if (path.includes('/log') || path.includes('/status')) result = {ok: true};
    else throw new Error(`Unexpected portal request: ${path}`);
    return new Response(JSON.stringify(result), {headers: {'Content-Type': 'application/json'}});
};
createRoot(document.getElementById('root')!).render(<StrictMode><AccountContext.Provider value={{handle: me.handle, signOut: () => {}}}><Dashboard me={me}/></AccountContext.Provider></StrictMode>);
