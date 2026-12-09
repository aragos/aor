type PanelEdge = 'top' | 'right' | 'bottom';

/** Discloses a panel in place. The glyph shows the moving edge and the direction of its next move. */
export function PanelEdgeToggle({edge, expanded, controls, label, className, onToggle}: {
    edge: PanelEdge;
    expanded: boolean;
    controls: string;
    label: string;
    className: string;
    onToggle: () => void;
}) {
    const toward = edge === 'right' ? !expanded : expanded;
    return <button type="button" className={`panel-edge-toggle ${className}`} data-edge={edge}
        aria-label={label} aria-controls={controls} aria-expanded={expanded} onClick={onToggle}>
        <span className="panel-edge-face" aria-hidden="true">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5"
                strokeLinecap="round" strokeLinejoin="round" focusable="false">
                <path d={toward ? 'M3 14h10M8 2v9M5 8l3 3 3-3' : 'M3 14h10M8 11V2M5 5l3-3 3 3'}/>
            </svg>
        </span>
        <span className="panel-edge-hint" aria-hidden="true">{label}</span>
    </button>;
}
