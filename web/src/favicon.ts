import {useEffect} from 'react';
import type {Snapshot} from './api';
import {agreementAttention} from './agreementAttention';

const icons = {
    ready: new URL('./assets/favicon-ready.svg', import.meta.url).href,
    waiting: new URL('./assets/favicon-waiting.svg', import.meta.url).href,
    reply: new URL('./assets/favicon-reply.svg', import.meta.url).href,
};
type FaviconState = keyof typeof icons;

/** Page metadata updates synchronously, including when background UI rendering is deferred. */
export function setTurnFavicon(state: FaviconState) {
    let icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
    if (!icon) {
        icon = document.createElement('link');
        icon.rel = 'icon';
        icon.type = 'image/svg+xml';
        document.head.appendChild(icon);
    }
    const href = icons[state];
    if (icon.href !== href) icon.href = href;
}

export function gameFavicon(snapshot: Snapshot): FaviconState {
    const viewer = snapshot.viewerId;
    if (!viewer || snapshot.status === 'CANCELLED' || snapshot.status === 'ABANDONED' ||
        snapshot.game.stage === 'FINISHED') return 'waiting';
    if (agreementAttention(snapshot).reply > 0) return 'reply';
    const action = snapshot.prompt?.players.includes(viewer) || snapshot.abandonment?.outstanding.includes(viewer);
    return action ? 'ready' : 'waiting';
}

export function useTurnFavicon(state: FaviconState) {
    useEffect(() => {
        setTurnFavicon(state);
        return () => setTurnFavicon('waiting');
    }, [state]);
}
