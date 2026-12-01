import {createContext, useContext} from 'react';
import {t} from './messages';

export const AccountContext = createContext<{handle: string; signOut: () => void} | {openSignIn: () => void} | null>(null);

/** Hosted identity and navigation share the page's overview bar. */
export function AccountControls({showGames = true}: {showGames?: boolean}) {
    const account = useContext(AccountContext);
    if (!account) return null;
    if ('openSignIn' in account) return <nav className="account-controls" aria-label={t('hosted.account')}>
        <button className="secondary guest-sign-in" onClick={account.openSignIn}>{t('hosted.sign-in-to-play')}</button>
    </nav>;
    return <nav className="account-controls" aria-label={t('hosted.account')}>
        {showGames && <a href="/play">{t('hosted.my-games')}</a>}
        <span>@{account.handle}</span>
        <button className="secondary" onClick={account.signOut}>{t('hosted.sign-out')}</button>
    </nav>;
}
