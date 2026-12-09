import {useLayoutEffect, useRef} from 'react';
import type {CommodityPayoutView, PlayerView, PublicCatalog, Snapshot} from './api';
import {PlayerLabel, PlayerLabels} from './IdentityLabel';
import {advanceName, label, playerName, provinceName} from './labels';
import {t} from './messages';
import {TableIcon} from './TableIcon';
import {HelpLink} from './HelpLink';
import {MiseryBox} from './MiseryBox';
import {CommodityIcon, PlayerPiece} from './map/MapSymbols';
import {useMapSelection} from './map/MapSelection';
import {LeaderCredit} from './LeaderCredit';
import {AdvancePrice} from './AdvancePrice';
import {finiteDecisions, leaderReference} from './decisionOffers';
import {DecisionAction} from './DecisionActions';

interface AdvanceActions {
    snapshot: Snapshot;
    busy: boolean;
    submit: (command: string) => Promise<boolean>;
}

export function Emblem({player, size = 20}: {player: Pick<PlayerView, 'capital'>; size?: number}) {
    return <svg width={size} height={size} viewBox="-28 -28 56 56" aria-hidden="true">
        <PlayerPiece capital={player.capital} size={44}/>
    </svg>;
}

export function Commodity({commodity}: {commodity: string}) {
    return <span className="commodity-name"><svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
        <CommodityIcon commodity={commodity}/></svg>{label(commodity, 'commodity')}</span>;
}

/** The native top layer keeps expanded details outside the strip’s layout and clipping. */
function PlayerDetails({player, catalog, capitalBidOrder}: {
    player: PlayerView;
    catalog: PublicCatalog | null;
    capitalBidOrder: number;
}) {
    const ref = useRef<HTMLDivElement>(null);
    useLayoutEffect(() => {
        const panel = ref.current;
        const details = panel?.closest('details');
        const summary = details?.querySelector('summary');
        if (!panel || !details || !summary) return;
        panel.popover = 'auto';
        const position = () => {
            const bounds = summary.getBoundingClientRect();
            const width = Math.min(320, innerWidth - 24);
            const top = Math.min(bounds.bottom + 6, innerHeight - 100);
            Object.assign(panel.style, {width: `${width}px`, top: `${top}px`,
                left: `${Math.max(12, Math.min(bounds.left, innerWidth - width - 12))}px`,
                maxHeight: `${innerHeight - top - 12}px`});
        };
        const sync = () => {
            // Keep a second summary tap inside the popover's scope so it closes the details.
            if (details.open) {position(); panel.showPopover({source: summary});}
            else panel.hidePopover();
        };
        const dismissed = () => {
            if (!panel.matches(':popover-open')) details.open = false;
        };
        details.addEventListener('toggle', sync);
        panel.addEventListener('toggle', dismissed);
        window.addEventListener('resize', position);
        document.addEventListener('scroll', position, true);
        return () => {
            details.removeEventListener('toggle', sync);
            panel.removeEventListener('toggle', dismissed);
            window.removeEventListener('resize', position);
            document.removeEventListener('scroll', position, true);
            panel.hidePopover();
        };
    }, []);
    const advances = catalog?.advances.filter(advance => player.advances.includes(advance.id));
    const categories = [...new Set(advances?.map(advance => advance.category))];
    return <div ref={ref} className="player-detail" role="region" aria-label={player.name}>
        <dl className="detail-list">
            {capitalBidOrder > 0 && <div className="player-capital-bid-order"><dt>{t('game.capitalBidOrder')}</dt><dd>{capitalBidOrder}</dd></div>}
            <div className="written-cash"><dt title={t('game.writtenCashHelp')}>{t('game.writtenCash')}</dt><dd>${player.writtenCash}</dd></div>
            {player.poolAvailable && <div className="player-pool-detail"><dt>{t('game.pool')}</dt><dd>{player.poolTokens}</dd></div>}
            <div><dt>{t('game.tokens')}</dt><dd>{player.stockTokens}</dd></div>
            <div><dt>{t('game.boardMarkers')}</dt><dd>{player.boardMarkers}</dd></div>
        </dl>
        <h4>{t('game.advances')}</h4>
        {!player.advances.length ? <p className="player-no-advances">{t('game.noAdvances')}</p> : advances ? categories.map(category => <section className="player-advance-category" data-advance-category={category} key={category}>
            <h5>{label(category, 'category')}</h5>
            <ul className="plain-list">{advances.filter(advance => advance.category === category).map(advance => <li key={advance.id}>{advanceName(advance.id)}</li>)}</ul>
        </section>) : <ul className="plain-list">{player.advances.map(advance => <li key={advance}>{advanceName(advance)}</li>)}</ul>}
    </div>;
}

export function PlayerOverview({snapshot, compact}: {snapshot: Snapshot; compact: boolean}) {
    const {playerPicker, selectedAction, setSelectedAction} = useMapSelection();
    const order = snapshot.game.turnOrder.length ? snapshot.game.turnOrder : snapshot.game.capitalOrder;
    const players = [...snapshot.game.players].sort((first, second) => {
        const a = order.indexOf(first.id), b = order.indexOf(second.id);
        return (a < 0 ? Infinity : a) - (b < 0 ? Infinity : b);
    });
    return <section id="player-overview" className="player-overview" data-compact={compact} aria-label={t('game.table')}><div className="player-summary-grid">
        {players.map(player => {
            const submitted = snapshot.submitted.includes(player.id);
            const finished = snapshot.game.stage === 'FINISHED';
            const active = snapshot.prompt?.players.includes(player.id);
            const acting = active && !submitted && !finished;
            const status = finished ? t('game.finished') : submitted ? t('game.submitted') : '';
            const fleet = player.ships.fleet === 'NONE' ? '—' : `${label(player.ships.fleet, 'fleet')} ${player.ships.level}`;
            const swap = finiteDecisions(snapshot).find(offer => offer.kind === 'order-swap' && offer.subject.id === player.id)?.command;
            const eligible = playerPicker?.eligible.includes(player.id) || !!swap;
            const picked = playerPicker?.selected.includes(player.id) || (!!swap && selectedAction === swap);
            const person = (snapshot.accountId || snapshot.viewerId === null) ? player.name.replace(/^@/, '') : player.name;
            const orderBox = snapshot.game.orderBoxes[player.id];
            const score = snapshot.game.scores.find(score => score.player === player.id);
            const scoreValue = score ? score.total ?? t('game.chaos') : '—';
            const whiteMarkers = snapshot.game.board.filter(province => province.marker?.owner === player.id && province.marker.side === 'WHITE').length;
            return <details data-player={player.id} key={player.id} className={`player-summary ${player.id === snapshot.viewerId ? 'is-viewer' : ''} ${active ? 'is-active' : ''} ${eligible ? 'eligible-target' : ''} ${picked ? 'picked-target' : ''}`}>
                <summary aria-pressed={eligible ? picked : undefined} onClick={event => {
                    if (event.target instanceof Element && event.target.closest('button, a')) return;
                    if (eligible) { if (swap) setSelectedAction(selectedAction === swap ? '' : swap); else playerPicker?.pick(player.id);}
                }} aria-label={`${playerName(snapshot, player.id)}, ${player.name}${orderBox !== undefined ? `, ${t('order.box', {box: orderBox})}` : ''}${status ? `, ${status}` : compact && acting ? `, ${t('table.playerActing')}` : ''}, ${t('game.cash')} $${player.cash}, ${t('table.income')} ${player.income ? `$${player.income.ordinary}` : t('table.unavailable')}, ${t('game.misery')} ${player.misery ?? t('game.chaos')}, ${t('game.ships')} ${fleet}, ${player.handCount} ${t('game.cards')}, ${player.advances.length} ${t('game.advances')}, ${t('game.score')} ${scoreValue}`}>
                    <span className="player-identity"><Emblem player={player}/><span className="player-labels"><strong>{player.capital ? provinceName(player.capital) : person}</strong>
                        {player.capital && <span className="player-person" title={player.name}>{person}</span>}</span>
                        {player.id === snapshot.viewerId && <small>{t('table.you')}</small>}</span>
                    {compact && (acting || submitted) && !finished &&
                        <span className="player-compact-status">{submitted ? status : t('table.playerActing')}</span>}
                    <span className="player-money"><span title={t('game.cash')} aria-label={`${t('game.cash')}: $${player.cash}`}><TableIcon kind="cash"/> <b>${player.cash}</b></span>
                        <span className="income-value"><HelpLink topic="income-track" compact={false} label={t('reference.income-track')}>
                            <TableIcon kind="income"/> <b>{player.income ? `$${player.income.ordinary}` : '—'}</b>
                        </HelpLink></span>
                        <span className="player-advance-count" title={t('game.advances')} aria-label={`${t('game.advances')}: ${player.advances.length}`}><TableIcon kind="advances"/> <b>{player.advances.length}</b></span></span>
                    <span className="player-stats"><HelpLink topic="misery-track" compact={false} label={t('table.miseryTrack')}>
                        <TableIcon kind="misery"/> <MiseryBox value={player.misery} track={snapshot.game.catalog?.miseryTrack}/>
                    </HelpLink>
                        <span title={t('game.cards')}><TableIcon kind="cards"/> {player.handCount}</span>
                        <HelpLink topic="shipping-track" compact={false} label={t('table.shippingTrack')}><TableIcon kind="ship"/> {fleet}</HelpLink></span>
                    <span className="player-status-row">
                        <span className="player-score"><span>{t('game.score')}</span><b>{scoreValue}</b></span>
                        {orderBox !== undefined && <span className="player-turn-order"><HelpLink topic="turn-order" compact={false}
                            label={t('reference.turnOrder')}>{t('order.box', {box: orderBox})}</HelpLink></span>}
                        {player.poolAvailable && <span className="player-pool" title={t('table.poolTokens')} aria-label={`${t('table.poolTokens')}: ${player.poolTokens}`}><TableIcon kind="token"/><b>{player.poolTokens}</b><small>{t('table.poolTokens')}</small></span>}
                        {!finished && submitted && <span className="player-status">{status}</span>}
                    </span>
                    {snapshot.game.stage === 'EXPANSION' && <span className="player-white-markers" aria-label={`${t('table.whiteMarkers')}: ${whiteMarkers}`}>
                        <b>{whiteMarkers}</b><small>{t('table.whiteMarkers')}</small>
                    </span>}
                    {eligible && <span className="target-status">{t(picked ? 'table.selectedTarget' : 'table.legalTarget')}</span>}
                </summary><PlayerDetails player={player} catalog={snapshot.game.catalog}
                    capitalBidOrder={snapshot.game.capitalOrder.indexOf(player.id) + 1}/>
            </details>;
        })}
    </div></section>;
}

export function Payouts({snapshot, payout}: {snapshot: Snapshot; payout: CommodityPayoutView}) {
    return <span className="payouts">{payout.owners.map(owner => {
        const player = snapshot.game.players.find(candidate => candidate.id === owner.player);
        return <span key={owner.player} className="owner-payout" title={`${playerName(snapshot, owner.player)}: $${owner.payout}`}>
            {player && <Emblem player={player} size={15}/>}<span className="sr-only">{playerName(snapshot, owner.player)} </span><b>${owner.payout}</b>
        </span>;
    })}</span>;
}

export function CommodityAdjustments({payout}: {payout: CommodityPayoutView}) {
    return <span className="adjustment-badges">{(['SHORTAGE', 'SURPLUS'] as const).map(adjustment => {
        const count = payout.adjustments.filter(marker => marker === adjustment).length;
        return count > 0 && <span key={adjustment} className={`adjustment-badge ${adjustment}`}>
            {adjustment === 'SHORTAGE' ? '↑' : '↓'} {label(adjustment, 'adjustment')} ×{count}
        </span>;
    })}</span>;
}

export function CommodityValueNote({snapshot}: {snapshot: Snapshot}) {
    return snapshot.game.board.some(province => province.marker?.side === 'WHITE')
        ? <p className="small muted commodity-value-note">{t('table.currentCommodityControl')}</p> : null;
}

export function UnplayedLeaders({snapshot, advance}: {snapshot: Snapshot; advance: string}) {
    const {setInspection} = useMapSelection();
    const availability = snapshot.game.unplayedAdvanceLeaders?.find(candidate => candidate.advance === advance);
    if (!availability?.epochs.some(epoch => epoch.leaders.length)) return null;
    return <span className="unplayed-leaders" title={t('table.unplayedLeadersHint')}>
        <span>{t('table.unplayedLeaders')}</span>
        {availability.epochs.flatMap(epoch => epoch.leaders.map(leader => {
            const name = label(leader, 'leader');
            const printedEpoch = ['I', 'II', 'III'][epoch.epoch - 1];
            return <button type="button" className="unplayed-leader" key={leader}
                data-unplayed-leader={leader} title={`${name} · ${t('game.epoch')} ${printedEpoch}`}
                aria-label={`${name} · ${t('game.epoch')} ${printedEpoch}`}
                onClick={() => setInspection({kind: 'history-card', id: leaderReference(leader)})}>
                {printedEpoch}
            </button>;
        }))}
    </span>;
}

export function Markets({snapshot}: {snapshot: Snapshot}) {
    return <section className="markets-workspace" aria-label={t('table.markets')}>
        <CommodityValueNote snapshot={snapshot}/>
        <div className="market-grid">{snapshot.game.commodityPayouts.map(payout => <article className="market-tile" data-commodity={payout.commodity} key={payout.commodity}>
            <span className="market-name"><Commodity commodity={payout.commodity}/>
                <HelpLink topic={`commodity-${payout.commodity.toLowerCase()}`}
                    label={`${label(payout.commodity, 'commodity')} · ${t('table.fullPayouts')}`}/></span>
            <CommodityAdjustments payout={payout}/><Payouts snapshot={snapshot} payout={payout}/>
        </article>)}</div>
    </section>;
}

export function AdvanceTiles({snapshot, busy, submit}: AdvanceActions) {
    const {selectedAdvance, setSelectedAdvance, setSelected, setSelectedCard, setPicker, setInspection, setSelectedAction} = useMapSelection();
    const me = snapshot.game.players.find(player => player.id === snapshot.viewerId);
    const advances = snapshot.game.catalog?.advances ?? [];
    const categories = [...new Set(advances.map(advance => advance.category))];
    return <section className="advances-workspace" aria-label={t('game.advances')}>
        <PlayedLeaders snapshot={snapshot} busy={busy} submit={submit}/>
        {categories.map(category => <div className="advance-category" key={category}>
            <h3>{label(category, 'category')}{me && <> <small>{advances.filter(advance => advance.category === category && me.advances.includes(advance.id)).length}</small></>}</h3>
            <div className="advance-tiles">{advances.filter(advance => advance.category === category).map(advance => {
                const offer = snapshot.game.advanceOffers.find(candidate => candidate.advance === advance.id);
                const owners = snapshot.game.players.filter(player => player.advances.includes(advance.id));
                const owned = me?.advances.includes(advance.id);
                const available = offer?.unavailableReason === null && snapshot.legalChoices.commands.includes(`buy-advance ${advance.letter}`);
                return <div className={`object-control advance-control ${owned ? 'owned' : ''} ${available ? 'available' : ''}`} key={advance.id}><button type="button" data-advance={advance.id} className={`advance-tile ${owned ? 'owned' : ''} ${available ? 'available' : ''} ${offer?.leaderDiscounts?.length ? 'discounted' : ''}`} key={advance.id}
                    aria-pressed={selectedAdvance === advance.id} onClick={() => {
                        if (!available) {
                            setInspection({kind: 'advance', id: advance.id});
                            return;
                        }
                        setSelectedAction(''); setInspection(null); setSelectedAdvance(advance.id); setSelected(''); setSelectedCard(''); setPicker(null);
                    }}>
                    <span className="advance-letter">{advance.letter}</span><strong>{advanceName(advance.id)}</strong>
                    <AdvancePrice offer={offer} printedCost={advance.cost} compact/>
                    {owners.length > 0 && <span className="advance-owner-symbols">
                        <span className="sr-only">{t('advance.owners')}: </span>
                        {owners.map(player => <span key={player.id} title={playerName(snapshot, player.id)}>
                            <Emblem player={player} size={15}/><span className="sr-only">{playerName(snapshot, player.id)} </span>
                        </span>)}
                    </span>}
                    {available && <small className="advance-available">{t('table.available')}</small>}
                    {offer?.unavailableReason && <small>{t(`error.${offer.unavailableReason}`)}</small>}
                </button><UnplayedLeaders snapshot={snapshot} advance={advance.id}/></div>;
            })}</div>
        </div>)}
    </section>;
}

export function PlayedLeaders({snapshot, busy, submit}: AdvanceActions) {
    const {setInspection} = useMapSelection();
    const leaders = snapshot.game.effects.leaders;
    if (!leaders.length) return null;
    return <section className="leader-list" aria-label={t('game.leaders')}><h3>{t('game.leaders')}</h3>{leaders.map(leader => {
        const credits = snapshot.game.playedLeaderDiscounts?.find(candidate => candidate.leader === leader.leader);
        const inBox = leader.role === 'DISPLAY';
        const claim = finiteDecisions(snapshot).find(offer => offer.kind === 'patronage' && offer.subject.id === leaderReference(leader.leader));
        const payment = snapshot.game.patronageOffers?.find(offer => offer.command === claim?.command);
        return <article key={leader.leader} className={inBox ? 'leader-in-box' : 'leader-exposed'} data-played-leader={leader.leader}>
            <span className="leader-role">{inBox ? t('table.inTheBox') : label(leader.role, 'leaderRole')}</span>
            <button type="button" className="map-link" onClick={() => setInspection({kind: 'history-card', id: leaderReference(leader.leader)})}>{label(leader.leader, 'leader')}</button>
            <p className="small"><PlayerLabel snapshot={snapshot} id={leader.owner}/></p>
            {leader.mongolEnhanced && <p className="small leader-enhancement">{t('table.mongolEnhanced')}</p>}
            {credits && <><p className="leader-credits-label">{t(credits.usable ? 'table.yourLeaderCredits' : 'table.leaderCredits')}</p>
                {credits.discounts.map(discount => <div className="leader-discount" key={discount.advance}>
                    <span>{advanceName(discount.advance)}</span><LeaderCredit amount={credits.usable ? discount.effectiveDiscount : discount.conditionalAmount}
                        writtenRecordBonus={discount.writtenRecordBonus} includesWrittenRecord={credits.usable}/>
                </div>)}</>}
            {leader.role === 'EXPOSED' && <p className="small">{t('game.protection')}: ${leader.protectionCash}</p>}
            {leader.patronageClaimants.length > 0 && <p className="small">{t('game.claimants')}: <PlayerLabels snapshot={snapshot} ids={leader.patronageClaimants}/></p>}
            {claim && payment && <div className="patronage-purchase">
                <p><PlayerLabel snapshot={snapshot} id={payment.payer}/>: ${snapshot.game.players.find(player => player.id === payment.payer)?.cash} → ${payment.payerCashAfter}</p>
                <p><PlayerLabel snapshot={snapshot} id={payment.recipient}/>: ${snapshot.game.players.find(player => player.id === payment.recipient)?.cash} → ${payment.recipientCashAfter}</p>
                <DecisionAction inline className="patronage-action" disabled={busy}
                    onClick={() => {void submit(claim.command);}}>{t('action.patronize')} {label(leader.leader, 'leader')} · ${payment.cost}</DecisionAction>
            </div>}
        </article>;
    })}</section>;
}
