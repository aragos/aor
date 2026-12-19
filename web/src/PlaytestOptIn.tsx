import {useEffect, useState} from 'react';
import {request} from './api';
import {t} from './messages';
import './playtest.css';

/** An unchecked or unmounted control grants no permission, including while checking a new setup. */
export function playtestSelection(form: HTMLFormElement) {
    return new FormData(form).has('playtest') ? {playtest: true} : {};
}

export function PlaytestOptIn({humans, bots, options, disabled}: {
    humans: number; bots: number; options: Record<string, string>; disabled: boolean;
}) {
    if (humans !== 1 || bots < 2) return null;
    return <Consent key={JSON.stringify([bots, options])} players={humans + bots}
        options={options} disabled={disabled}/>;
}

/** Mounted per setup, so changing options or opponents cannot carry consent forward. */
function Consent({players, options, disabled}: {
    players: number; options: Record<string, string>; disabled: boolean;
}) {
    const [eligible, setEligible] = useState(false);
    const [failed, setFailed] = useState(false);
    const [attempt, setAttempt] = useState(0);
    const [checked, setChecked] = useState(false);
    useEffect(() => {
        const controller = new AbortController();
        const {signal} = controller;
        const reset = () => setChecked(false);
        window.addEventListener('pageshow', reset);
        void request<{eligible: boolean}>('/api/playtests/eligibility', undefined, {players, options},
            signal, {readOnly: true}).then(result => {
                if (!signal.aborted) setEligible(result.eligible);
            }).catch(() => {if (!signal.aborted) setFailed(true);});
        return () => {
            controller.abort();
            window.removeEventListener('pageshow', reset);
        };
    }, [players, options, attempt]);
    if (failed) return <div className="button-row">
        <span role="status">{t('playtest.checkFailed')}</span>
        <button type="button" className="secondary" disabled={disabled} onClick={() => {
            setFailed(false);
            setAttempt(value => value + 1);
        }}>{t('hosted.retry')}</button>
    </div>;
    if (!eligible) return null;
    return <div className="playtest-consent">
        <label><input type="checkbox" name="playtest" checked={checked} autoComplete="off"
            aria-describedby="playtest-details" onChange={event => setChecked(event.target.checked)}
            disabled={disabled}/>{t('playtest.join')}</label>
        <p id="playtest-details">{t('playtest.scope')} <a href="/privacy.html#playtesting"
            target="_blank" rel="noreferrer">{t('hosted.privacy-policy')}</a></p>
    </div>;
}
