import {useId, useRef, useState} from 'react';
import type {FormEvent} from 'react';
import type {
    AgreementOfferView, AgreementRequest, AgreementsView, PayoutScale, PayoutSize, Snapshot,
} from './api';
import {LabelMessage, PlayerLabel, PlayerLabels} from './IdentityLabel';
import {playerName} from './labels';
import {t} from './messages';

export type WriteAgreement = (operation: AgreementRequest) => Promise<boolean>;

function payoutRange(size: PayoutSize, scale: PayoutScale) {
    if (scale.ranges) {
        const range = scale.ranges[size];
        return range ? formatRange(range.min, range.max) : t('agreements.emptyBand');
    }
    // Preserve the original terms for offers saved with thresholds alone.
    if (size === 'HIGH') return t('agreements.atLeast', {amount: scale.highFrom});
    const min = size === 'LOW' ? 1 : scale.mediumFrom;
    const max = (size === 'LOW' ? scale.mediumFrom : scale.highFrom) - 1;
    return max < min ? t('agreements.emptyBand') : formatRange(min, max);
}

function formatRange(min: number, max: number) {
    return max === min ? t('agreements.amount', {amount: min}) : t('agreements.range', {min, max});
}

function payoutLabel(size: PayoutSize, scale: PayoutScale | null) {
    const name = t(`agreements.size.${size}`);
    return scale ? t('agreements.sizeWithRange', {size: name, range: payoutRange(size, scale)}) : name;
}

function PayoutChoice({label, size, scale, disabled, onChange}: {
    label: string; size: PayoutSize; scale: PayoutScale | null; disabled?: boolean;
    onChange: (next: PayoutSize) => void;
}) {
    return <label>{label}<select value={size} disabled={disabled}
        onChange={event => onChange(event.target.value as PayoutSize)}>
        {(['LOW', 'MEDIUM', 'HIGH'] as const).map(band =>
            <option key={band} value={band}>{payoutLabel(band, scale)}</option>)}
    </select></label>;
}

function SignedTerms({snapshot, offer}: {snapshot: Snapshot; offer: AgreementOfferView}) {
    const players = {proposer: <PlayerLabel snapshot={snapshot} id={offer.proposer}/>,
        target: <PlayerLabel snapshot={snapshot} id={offer.target}/>};
    if (offer.kind === 'ATTACK') return <LabelMessage
        text={t(offer.allies === 1 ? 'agreements.attackOne' : 'agreements.attackMany')}
        values={{...players, count: offer.allies}}/>;
    function band(size: PayoutSize) {
        const name = t(`agreements.size.${size}`).toLowerCase();
        return offer.scale ? t('agreements.payoutBand', {band: name, range: payoutRange(size, offer.scale)})
            : t('agreements.payoutBandOnly', {band: name});
    }
    return <>
        <LabelMessage text={t('agreements.payoutTerms')}
            values={{...players, payout: offer.size && band(offer.size)}}/>
        {offer.returnSize ? <> <LabelMessage text={t('agreements.returnTerms')}
            values={{...players, payout: band(offer.returnSize)}}/></> :
            <> <LabelMessage text={t('agreements.legacyReturn')} values={players}/></>}
    </>;
}

function AgreementComposer({snapshot, view, busy, write}: {
    snapshot: Snapshot; view: AgreementsView; busy: boolean; write: WriteAgreement;
}) {
    const formId = useId();
    const toggle = useRef<HTMLButtonElement>(null);
    const [expanded, setExpanded] = useState(false);
    const [kind, setKind] = useState(view.payoutTargets.length ? 'PAYOUT' : 'ATTACK');
    const [chosenTarget, setChosenTarget] = useState<string | null>(null);
    const [size, setSize] = useState<PayoutSize>('MEDIUM');
    const [allies, setAllies] = useState(1);
    const payout = view.payoutTargets.length > 0 && (kind === 'PAYOUT' || !view.attackTargets.length);
    const targets = payout ? view.payoutTargets : view.attackTargets.map(option => option.target);
    const target = chosenTarget === null && targets.length === 1 ? targets[0]
        : chosenTarget && targets.includes(chosenTarget) ? chosenTarget : '';
    const maximum = view.attackTargets.find(option => option.target === target)?.maxAllies ?? 0;
    const valid = !!target && (payout || allies <= maximum);
    async function sendOffer(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const form = event.currentTarget;
        if (!valid || busy) return;
        const sent = await write(payout ? {operation: 'PROPOSE_PAYOUT', target, size}
            : {operation: 'PROPOSE_ATTACK', target, allies});
        if (sent) {
            if (form.contains(document.activeElement)) toggle.current?.focus();
            setExpanded(false);
            setChosenTarget(null);
            setAllies(1);
            setSize('MEDIUM');
        }
    }
    return <>
        <button type="button" className="secondary agreement-new-offer" ref={toggle}
            aria-expanded={expanded} aria-controls={formId} onClick={() => setExpanded(!expanded)}>
            {t('agreements.newOffer')}
        </button>
        <form className="agreement-composer" id={formId} aria-label={t('agreements.newOffer')}
            hidden={!expanded} onSubmit={sendOffer}>
            <fieldset disabled={busy} className="agreement-fields" aria-label={t('agreements.proposal')}>
                <label>{t('agreements.proposal')}<select value={payout ? 'PAYOUT' : 'ATTACK'} onChange={event => {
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
                {payout ? <PayoutChoice label={t('agreements.size')} size={size} scale={view.scale} onChange={setSize}/>
                    : <label>{t('agreements.allies')}<select disabled={!target} value={allies <= maximum ? allies : ''}
                    onChange={event => setAllies(Number(event.target.value))}>
                    {allies > maximum && <option value="">{t('agreements.chooseCount')}</option>}
                    {Array.from({length: maximum}, (_, index) => <option key={index + 1}>{index + 1}</option>)}
                </select></label>}
            </fieldset>
            {payout && target && snapshot.viewerId && <p className="small muted"><LabelMessage
                text={t(view.remainingPlayers.indexOf(snapshot.viewerId) < view.remainingPlayers.indexOf(target)
                    ? 'agreements.before' : 'agreements.after')}
                values={{target: <PlayerLabel snapshot={snapshot} id={target}/>}}/></p>}
            {!payout && target && <p className="small muted">{attackCondition(allies)}</p>}
            <button disabled={busy || !valid}>{t('agreements.propose')}</button>
        </form>
    </>;
}

function attackCondition(allies: number) {
    return t(allies === 1 ? 'agreements.oneAlly' : 'agreements.manyAllies', {count: allies});
}

function OfferActions({offer, titleId, busy, write}: {
    offer: AgreementOfferView; titleId: string; busy: boolean; write: WriteAgreement;
}) {
    const [size, setSize] = useState<PayoutSize>('MEDIUM');
    const canCounter = offer.operations.includes('COUNTER');
    return <div className="agreement-actions" role="group" aria-labelledby={titleId}>
        {canCounter && <PayoutChoice label={t('agreements.returnSize')} size={size} scale={offer.scale}
            disabled={busy} onChange={setSize}/>}
        {offer.operations.map(operation =>
            <button type="button" key={operation} className={operation === 'DECLINE' || operation === 'WITHDRAW' ? 'secondary' : undefined}
                disabled={busy} onClick={() => void write(operation === 'COUNTER'
                    ? {operation, offerId: offer.id, size} : {operation, offerId: offer.id})}>
                {t(`agreements.action.${operation}`)}
            </button>)}
    </div>;
}

function needsViewerReply(offer: AgreementOfferView, viewer: string | null) {
    return viewer !== null && offer.pendingResponders.includes(viewer);
}

function OfferRow({snapshot, offer, current, busy, write}: {
    snapshot: Snapshot; offer: AgreementOfferView; current: boolean; busy: boolean; write?: WriteAgreement;
}) {
    const titleId = useId();
    const payout = offer.kind === 'PAYOUT';
    const declined = payout && offer.responses.some(reply => reply.operation === 'DECLINE');
    const needsReply = needsViewerReply(offer, snapshot.viewerId);
    const status = offer.agreed ? 'agreements.agreed' : declined ? 'agreements.declined'
        : offer.returnSize ? 'agreements.counter' : needsReply ? 'agreements.tab.reply' : null;
    const allies = offer.signatories.filter(id => id !== offer.proposer);
    return <article className="agreement-offer" data-offer-id={offer.id} aria-labelledby={titleId}>
        <header>
            <h3 id={titleId}><LabelMessage text={t(payout ? 'agreements.tradeTitle' : 'agreements.attackTitle')}
                values={{proposer: <PlayerLabel snapshot={snapshot} id={offer.proposer}/>,
                    target: <PlayerLabel snapshot={snapshot} id={offer.target}/>}}/></h3>
            {status && <strong className="agreement-status">{t(status)}</strong>}
            {!current && <small className="muted">{t('agreements.turn', {turn: offer.turn})}</small>}
        </header>
        {payout ? <dl className="agreement-payouts">
            {offer.size && <div><dt>{t('agreements.offeredPayout')}</dt><dd>{payoutLabel(offer.size, offer.scale)}</dd></div>}
            {(offer.returnSize || offer.agreed) && <div><dt>{t('agreements.inReturn')}</dt>
                <dd>{offer.returnSize ? payoutLabel(offer.returnSize, offer.scale) : t('agreements.anyPayout')}</dd></div>}
        </dl> : <p>{attackCondition(offer.allies)}{allies.length > 0 && <> {t('agreements.joinedBy')}{' '}
            <PlayerLabels snapshot={snapshot} ids={allies}/></>}</p>}
        {payout && !needsReply && offer.pendingResponders.length > 0 && <p className="small muted">
            <LabelMessage text={t('agreements.awaitDecision')} values={{player: <PlayerLabel snapshot={snapshot} id={offer.pendingResponders[0]}/>}}/>
        </p>}
        {current && write && offer.operations.length > 0 && <OfferActions offer={offer} titleId={titleId} busy={busy} write={write}/>}
        {offer.responses.length > 0 && <details className="agreement-replies"><summary>{t('agreements.responses', {count: offer.responses.length})}</summary>
            <ol className="agreement-responses">{offer.responses.map((response, index) => <li key={index}>
                <PlayerLabel snapshot={snapshot} id={response.player}/> · {t(`agreements.response.${response.operation}`,
                    response.size ? {size: t(`agreements.size.${response.size}`).toLowerCase()} : {})}
            </li>)}</ol></details>}
    </article>;
}

export function AgreementPanel({snapshot, busy, write}: {snapshot: Snapshot; busy: boolean; write?: WriteAgreement}) {
    const view = snapshot.agreements;
    if (!view) return null;
    const offers = [...view.offers].reverse();
    const current = offers.filter(offer => offer.windowId === view.windowId).sort((a, b) =>
        Number(needsViewerReply(b, snapshot.viewerId)) - Number(needsViewerReply(a, snapshot.viewerId)));
    const past = offers.filter(offer => offer.windowId !== view.windowId);
    const canPropose = !!view.windowId && write && (view.payoutTargets.length > 0 || view.attackTargets.length > 0);
    return <div className="agreements-workspace">
        {view.windowId && view.turn != null && <div className="agreement-toolbar">
            <p className="small muted">{t('agreements.publicTerms', {turn: view.turn})}</p>
            {canPropose && <AgreementComposer key={`${snapshot.gameId}:${snapshot.viewerId}:${view.windowId}`}
                snapshot={snapshot} view={view} busy={busy} write={write}/>}
        </div>}
        {current.map(offer => <OfferRow key={offer.id} snapshot={snapshot} offer={offer} current busy={busy} write={write}/>)}
        {!canPropose && current.length === 0 && view.windowId && <p className="muted">{t('agreements.noOffers')}</p>}
        {past.length > 0 && <details className="agreement-history" open={view.windowId === null || undefined}>
            <summary>{t('agreements.history')}</summary>
            {past.map(offer => <OfferRow key={offer.id} snapshot={snapshot} offer={offer} current={false} busy={busy}/>)}
        </details>}
    </div>;
}

export function AgreementReminders({snapshot, open}: {snapshot: Snapshot; open?: () => void}) {
    const view = snapshot.agreements;
    const viewer = snapshot.viewerId;
    if (!view?.windowId || !viewer) return null;
    const reminders = view.offers.filter(offer => offer.windowId === view.windowId && offer.agreed &&
        offer.signatories.includes(viewer));
    if (!reminders.length) return null;
    return <aside className="agreement-reminders" aria-label={t('agreements.yourAgreements')}>
        {reminders.map(offer => <p key={offer.id}><SignedTerms snapshot={snapshot} offer={offer}/></p>)}
        {open && <button className="secondary" type="button" onClick={open}>{t('agreements.view')}</button>}
    </aside>;
}
