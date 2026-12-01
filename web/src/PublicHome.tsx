import {AppLogo} from './AppLogo';
import {t} from './messages';

export function PublicIntro({showSignIn = false}: {showSignIn?: boolean}) {
    return <header className="public-intro">
        <div className="public-wordmark"><span aria-hidden="true"><AppLogo/></span><h1 id="home-title">{t('hosted.home-title')}</h1></div>
        <p>{t('hosted.about')}</p>
        {showSignIn && <a className="public-sign-in-link" href="#sign-in">{t('hosted.sign-in-to-play')}</a>}
    </header>;
}

export function HomeFooter({publicInfo = false}: {publicInfo?: boolean}) {
    return <footer className="privacy-footer">
        {publicInfo && <p>{t('hosted.fan-project')}</p>}
        <nav aria-label={t('hosted.information')}>
            {publicInfo && <a href="https://github.com/aragos/aor">GitHub</a>}
            <a href="/privacy.html">{t('hosted.privacy-policy')}</a>
            {publicInfo && <a href="mailto:aor-online@googlegroups.com">{t('hosted.contact')}</a>}
        </nav>
    </footer>;
}
