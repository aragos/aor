import {useLayoutEffect, useRef, useState} from 'react';
import type {Snapshot} from './api';
import {advanceName} from './labels';
import {t} from './messages';
import {Commodity, CommodityAdjustments, Payouts} from './TablePanels';
import {useMapSelection} from './map/MapSelection';
import {finiteDecisions} from './decisionOffers';
import {CardRecurrence} from './CardRecurrence';
import {LeaderCredit, leaderCreditNote} from './LeaderCredit';
import {CommodityPayoutHelp} from './HelpLink';
import {useDragScroll} from './useDragScroll';
import {PanelEdgeToggle} from './PanelEdgeToggle';

/** Reveal a card within the hand's own viewport, without moving the board or page. */
function revealCard(container: HTMLDivElement, card: Element) {
    const viewport = container.getBoundingClientRect();
    const bounds = card.getBoundingClientRect();
    if (container.scrollWidth > container.clientWidth) {
        if (bounds.left < viewport.left) {
            container.scrollLeft += bounds.left - viewport.left;
        } else if (bounds.right > viewport.right) {
            container.scrollLeft += bounds.right - viewport.right;
        }
    }
    if (container.scrollHeight > container.clientHeight) {
        if (bounds.height > viewport.height || bounds.top < viewport.top) {
            container.scrollTop += bounds.top - viewport.top;
        } else if (bounds.bottom > viewport.bottom) {
            container.scrollTop += bounds.bottom - viewport.bottom;
        }
    }
}

/** The viewer's held cards are the shared selection surface for play, discard and trade. */
export function Hand({snapshot, busy, mobile}: {snapshot: Snapshot; busy: boolean; mobile: boolean}) {
    const {selectedCard, setSelectedCard, setSelected, setSelectedAdvance, setPicker, inspection,
        setInspection, selectedAction, setSelectedAction, setWorkspace, selectedArea, setSelectedArea} = useMapSelection();
    const [desktopExpanded, setDesktopExpanded] = useState(true);
    const [mobileExpanded, setMobileExpanded] = useState(false);
    const expanded = mobile ? mobileExpanded : desktopExpanded;
    const compactScroll = useRef(0);
    const expandedScroll = useRef(0);
    const previousExpanded = useRef(expanded);
    const references = snapshot.game.hand.map(card => card.reference).join('|');
    const drag = useDragScroll(`${references}|${expanded}`);
    const decisions = finiteDecisions(snapshot);
    const selectedReference = selectedCard || decisions.find(decision =>
        decision.subject.kind === 'card' && decision.command === selectedAction)?.subject.id;

    useLayoutEffect(() => {
        const container = drag.ref.current;
        if (!container) return;
        if (previousExpanded.current !== expanded) {
            container.scrollLeft = expanded ? 0 : compactScroll.current;
            container.scrollTop = expanded ? expandedScroll.current : 0;
            previousExpanded.current = expanded;
        }
        const selected = [...container.querySelectorAll('[data-hand-card]')].find(card =>
            card.getAttribute('data-hand-card') === selectedReference);
        if (selected) revealCard(container, selected);
    }, [drag.ref, expanded, selectedReference]);

    useLayoutEffect(() => {
        const container = drag.ref.current;
        if (!container) return;
        const observer = new ResizeObserver(() => {
            const focused = document.activeElement;
            const card = focused instanceof Element && container.contains(focused)
                ? focused.closest('.object-control')
                : container.querySelector('[data-hand-card][aria-pressed="true"]');
            if (card) revealCard(container, card);
        });
        observer.observe(container);
        return () => observer.disconnect();
    }, [drag.ref]);

    function setHandExpanded(next: boolean) {
        if (expanded === next) return;
        const container = drag.ref.current;
        if (container) {
            if (expanded) expandedScroll.current = container.scrollTop;
            else compactScroll.current = container.scrollLeft;
        }
        if (mobile) setMobileExpanded(next);
        else setDesktopExpanded(next);
    }

    return <section className={`table-hand ${expanded ? 'hand-expanded' : ''}`}
        data-empty={!references} aria-label={t('game.hand')}>
        {references && <PanelEdgeToggle edge="top" className="hand-toggle" expanded={expanded}
            controls="hand-cards" label={t(expanded ? 'hand.collapse' : 'hand.expand')}
            onToggle={() => setHandExpanded(!expanded)}/>}
        <div id="hand-cards" className="hand-cards" {...drag} onFocusCapture={event => {
            const card = event.target.closest('.object-control');
            if (card && drag.ref.current) revealCard(drag.ref.current, card);
        }}><div className="hand-card-layout">{snapshot.game.hand.map(card => {
            const offer = snapshot.game.cardOffers.find(candidate => candidate.reference === card.reference);
            const info = snapshot.game.cardInspections?.find(candidate => candidate.definition.id === card.definition.id);
            const commodities = offer?.commodities ?? info?.commodities ?? [];
            const discounts = offer?.leaderDiscounts ?? info?.leaderDiscounts ?? [];
            const [firstDiscount] = discounts;
            const sharedWrittenRecordBonus = firstDiscount && discounts.every(discount =>
                discount.writtenRecordBonus === firstDiscount.writtenRecordBonus)
                ? firstDiscount.writtenRecordBonus : null;
            const finite = decisions.find(decision =>
                decision.subject.kind === 'card' && decision.subject.id === card.reference);
            const selected = selectedReference === card.reference;
            const inspected = inspection?.kind === 'card' && inspection.id === card.reference;
            const playable = !!finite || !!offer?.playable;
            const burden = snapshot.game.burdenReferences.includes(card.reference);
            const status = finite ? t(finite.kind === 'return' ? 'action.return-card' : finite.kind === 'discard' ? 'action.discard' : 'action.offerCard')
                : !playable ? t('hand.notPlayable') : null;
            return <div className="object-control" key={card.reference}>
                <button type="button" data-hand-card={card.reference} aria-pressed={selected}
                    disabled={busy && playable}
                    className={`hand-card ${card.definition.kind} ${playable ? 'playable' : ''} ${inspected ? 'is-inspected' : ''}`}
                    onClick={() => {
                        if (card.definition.kind === 'commodity') {
                            setSelectedArea('');
                            setWorkspace('map');
                        }
                        if (finite) {
                            setInspection(card.definition.kind === 'commodity' && selectedAction !== finite.command
                                ? {kind: 'card', id: card.reference} : null);
                            setSelectedAction(selectedAction === finite.command ? '' : finite.command);
                            if (mobile) setHandExpanded(false);
                            return;
                        }
                        if (!offer?.playable) {
                            setInspection(card.definition.kind === 'commodity' && inspected ? {kind: 'closed'} : {kind: 'card', id: card.reference});
                            return;
                        }
                        setSelectedAction('');
                        setInspection(card.definition.kind === 'commodity' && selectedCard === card.reference && !inspection && !selectedArea ? {kind: 'closed'} : null);
                        setSelectedCard(card.reference);
                        setSelected(''); setSelectedAdvance('');
                        if (selectedCard !== card.reference) setPicker(null);
                        if (mobile) setHandExpanded(false);
                    }}>
                    <h3>{t(card.definition.messageId)}</h3>
                    {card.definition.kind === 'event' && <span className="hand-card-summary">
                        {t(`${card.definition.messageId}.summary`)}
                    </span>}
                    {commodities.map(commodity => {
                        const payout = snapshot.game.commodityPayouts.find(candidate => candidate.commodity === commodity);
                        return <span className="card-commodity" key={commodity}>
                            <Commodity commodity={commodity}/>{payout && <>
                                <CommodityAdjustments payout={payout}/><Payouts snapshot={snapshot} payout={payout}/>
                            </>}
                        </span>;
                    })}
                    {discounts.map(discount => <span className={`leader-discount${(discount.rebate ?? 0) > 0 ? ' has-rebate' : ''}`} key={discount.advance}>
                        <span>{advanceName(discount.advance)}{(discount.rebate ?? 0) > 0 && <strong className="leader-rebate"> · {t('card.advanceRebate', {amount: discount.rebate!})}</strong>}</span>
                        <LeaderCredit amount={discount.effectiveDiscount}
                            writtenRecordBonus={discount.writtenRecordBonus}
                            compact={sharedWrittenRecordBonus !== null}/>
                    </span>)}
                    {sharedWrittenRecordBonus !== null && <small className="hand-leader-note">
                        {leaderCreditNote(sharedWrittenRecordBonus)}
                    </small>}
                    <span className="hand-card-badges"><CardRecurrence definition={card.definition}/>
                        {burden && <span className="burden-badge">{t('game.burden')}</span>}
                        {status && <span className="hand-card-status">{status}</span>}
                    </span>
                </button>
                {commodities.length > 0 && <span className="card-track-links">
                    <CommodityPayoutHelp commodities={commodities}/>
                </span>}
            </div>;
        })}{snapshot.game.hand.length === 0 && <p className="muted">{t('game.noCards')}</p>}</div></div>
    </section>;
}
