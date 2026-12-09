import {useState} from 'react';
import type {
    AgreementOfferView, AgreementRequest, AgreementsView, PayoutScale, PayoutSize, Snapshot,
} from './api';
import {LabelMessage, PlayerLabel, PlayerLabels} from './IdentityLabel';
import {playerName} from './labels';
import {t} from './messages';

export type WriteAgreement = (operation: AgreementRequest) => Promise<boolean>;

function payoutRange(size: PayoutSize, scale: PayoutScale) {
    if (size === 'HIGH') return t('agreements.atLeast', {amount: scale.highFrom});
    const min = size === 'LOW' ? 1 : scale.mediumFrom;
    const max = (size === 'LOW' ? scale.mediumFrom : scale.highFrom) - 1;
    if (max < min) return t('agreements.emptyBand');
    return max === min ? t('agreements.amount', {amount: min}) : t('agreements.range', {min, max});
}

function OfferTerms({snapshot, offer}: {snapshot: Snapshot; offer: Pick<AgreementOfferView, 'kind' | 'target' | 'size' | 'proposer' | 'allies'>}) {
    return <LabelMessage text={t(offer.kind === 'PAYOUT' ? 'agreements.payoutTerms'
        : offer.allies === 1 ? 'agreements.attackOne' : 'agreements.attackMany')}
        values={{proposer: <PlayerLabel snapshot={snapshot} id={offer.proposer}/>,
            target: <PlayerLabel snapshot={snapshot} id={offer.target}/>,
            size: offer.size && t(`agreements.size.${offer.size}`).toLowerCase(), count: offer.allies}}/>;
}

function AgreementComposer({snapshot, view, busy, write}: {
    snapshot: Snapshot; view: AgreementsView; busy: boolean; write: WriteAgreement;
}) {
    const [kind, setKind] = useState(view.payoutTargets.length ? 'PAYOUT' : 'ATTACK');
    const [chosenTarget, setChosenTarget] = useState<string | null>(null);
    const [size, setSize] = useState<PayoutSize>('MEDIUM');
    const [allies, setAllies] = useState(1);
    const payout = kind === 'PAYOUT';
    const targets = payout ? view.payoutTargets : view.attackTargets.map(option => option.target);
    const target = chosenTarget === null && targets.length === 1 ? targets[0]
        : chosenTarget && targets.includes(chosenTarget) ? chosenTarget : '';
    const maximum = view.attackTargets.find(option => option.target === target)?.maxAllies ?? 0;
    const valid = !!target && (payout || allies <= maximum);
    return <form className="agreement-composer" onSubmit={event => {
        event.preventDefault();
        if (valid && !busy) void write(payout ? {operation: 'PROPOSE_PAYOUT', target, size}
            : {operation: 'PROPOSE_ATTACK', target, allies});
    }}>
        <p className="small muted">{t('agreements.publicTerms')}</p>
        <fieldset disabled={busy} className="agreement-fields" aria-label={t('agreements.proposal')}>
            <label>{t('agreements.proposal')}<select value={kind} onChange={event => {
                setKind(event.target.value); setChosenTarget(null); setAllies(1);
            }}>
                {(view.payoutTargets.length > 0 || payout) && <option disabled={!view.payoutTargets.length} value="PAYOUT">{t('agreements.payout')}</option>}
                {(view.attackTargets.length > 0 || !payout) && <option disabled={!view.attackTargets.length} value="ATTACK">{t('agreements.attack')}</option>}
            </select></label>
            <label>{t(payout ? 'agreements.recipient' : 'agreements.target')}<select value={target}
                onChange={event => {setChosenTarget(event.target.value); setAllies(1);}}>
                {!target && <option value="">{t('agreements.choosePlayer')}</option>}
                {targets.map(id => <option key={id} value={id}>{playerName(snapshot, id)}</option>)}
            </select></label>
            {payout ? <label>{t('agreements.size')}<select value={size}
                onChange={event => setSize(event.target.value as PayoutSize)}>
                {(['LOW', 'MEDIUM', 'HIGH'] as const).map(band =>
                    <option key={band} value={band}>{t(`agreements.size.${band}`)}</option>)}
            </select></label> : <label>{t('agreements.allies')}<select disabled={!target} value={allies <= maximum ? allies : ''}
                onChange={event => setAllies(Number(event.target.value))}>
                {allies > maximum && <option value="">{t('agreements.chooseCount')}</option>}
                {Array.from({length: maximum}, (_, index) => <option key={index + 1}>{index + 1}</option>)}
            </select></label>}
        </fieldset>
        {payout && view.scale && <p className="small">{t('agreements.scale', {
            size: t(`agreements.size.${size}`), range: payoutRange(size, view.scale),
        })}</p>}
        {target && snapshot.viewerId && <p className="agreement-preview"><OfferTerms snapshot={snapshot}
            offer={{proposer: snapshot.viewerId, kind: payout ? 'PAYOUT' : 'ATTACK', target, size, allies}}/></p>}
        {payout && target && snapshot.viewerId && <p className="small muted"><LabelMessage
            text={t(view.remainingPlayers.indexOf(snapshot.viewerId) < view.remainingPlayers.indexOf(target)
                ? 'agreements.before' : 'agreements.after')}
            values={{target: <PlayerLabel snapshot={snapshot} id={target}/>}}/></p>}
        <button disabled={busy || !valid}>{t('agreements.propose')}</button>
    </form>;
}

function OfferRow({snapshot, offer, current, busy, write}: {
    snapshot: Snapshot; offer: AgreementOfferView; current: boolean; busy: boolean; write?: WriteAgreement;
}) {
    return <article className="agreement-offer" data-offer-id={offer.id}>
        <header><strong>{t(offer.agreed ? 'agreements.agreed' : 'agreements.offer')}</strong>
            <span className="small muted">{t('agreements.turn', {turn: offer.turn})}</span></header>
        <p><OfferTerms snapshot={snapshot} offer={offer}/></p>
        {offer.size && offer.scale && <p className="small">{t('agreements.offerScale', {
            size: t(`agreements.size.${offer.size}`), range: payoutRange(offer.size, offer.scale),
        })}</p>}
        <p className="small">{t('agreements.signed')} <PlayerLabels snapshot={snapshot} ids={offer.signatories}/></p>
        {offer.responses.length > 0 && <details><summary>{t('agreements.responses', {count: offer.responses.length})}</summary>
            <ol className="agreement-responses">{offer.responses.map((response, index) => <li key={index}>
                <PlayerLabel snapshot={snapshot} id={response.player}/> · {t(`agreements.response.${response.operation}`)}
            </li>)}</ol></details>}
        {current && write && offer.operations.length > 0 && <div className="button-row">{offer.operations.map(operation =>
            <button type="button" key={operation} className={operation === 'JOIN' ? undefined : 'secondary'}
                disabled={busy} onClick={() => void write({operation, offerId: offer.id})}>
                {t(operation === 'JOIN' && offer.kind === 'PAYOUT' ? 'agreements.agree' : `agreements.action.${operation}`)}
            </button>)}</div>}
    </article>;
}

export function AgreementPanel({snapshot, busy, write}: {snapshot: Snapshot; busy: boolean; write?: WriteAgreement}) {
    const view = snapshot.agreements;
    if (!view) return null;
    const offers = [...view.offers].reverse();
    const current = offers.filter(offer => offer.windowId === view.windowId);
    const past = offers.filter(offer => offer.windowId !== view.windowId);
    const canPropose = !!view.windowId && write && (view.payoutTargets.length > 0 || view.attackTargets.length > 0);
    return <div className="agreements-workspace">
        {current.map(offer => <OfferRow key={offer.id} snapshot={snapshot} offer={offer} current busy={busy} write={write}/>)}
        {canPropose && <AgreementComposer key={`${snapshot.gameId}:${snapshot.viewerId}:${view.windowId}`} snapshot={snapshot} view={view} busy={busy} write={write}/>}
        {!canPropose && current.length === 0 && view.windowId && <p className="muted">{t('agreements.noOffers')}</p>}
        {past.length > 0 && <details className="agreement-history" open={view.windowId === null || undefined}>
            <summary>{t('agreements.history')}</summary>
            {past.map(offer => <OfferRow key={offer.id} snapshot={snapshot} offer={offer} current={false} busy={busy}/>)}
        </details>}
    </div>;
}

export function AgreementReminders({snapshot, open}: {snapshot: Snapshot; open: () => void}) {
    const view = snapshot.agreements;
    const viewer = snapshot.viewerId;
    if (!view?.windowId || !viewer) return null;
    const reminders = view.offers.filter(offer => offer.windowId === view.windowId && offer.agreed &&
        offer.signatories.includes(viewer));
    if (!reminders.length) return null;
    return <aside className="agreement-reminders" aria-label={t('agreements.yourAgreements')}>
        {reminders.map(offer => <p key={offer.id}><OfferTerms snapshot={snapshot} offer={offer}/></p>)}
        <button className="secondary" type="button" onClick={open}>{t('agreements.view')}</button>
    </aside>;
}
