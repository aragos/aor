import {useLayoutEffect, useRef, useState} from 'react';
import type {CSSProperties, KeyboardEvent, PointerEvent} from 'react';
import {CardInspectionDialog} from './CardInspectionDialog';
import type {CropArea} from './feedbackCapture';
import {t} from './messages';

const clamp = (value: number, max = 1) => Math.max(0, Math.min(value, max));

export function FeedbackCrop({capture, cancel, select}: {
    capture: HTMLCanvasElement; cancel: () => void; select: (area: CropArea) => void;
}) {
    const [area, setArea] = useState<CropArea>({x: .25, y: .3, width: .5, height: .4});
    const origin = useRef<{x: number; y: number} | null>(null);
    const surface = useRef<HTMLDivElement>(null);
    useLayoutEffect(() => {
        const element = surface.current;
        element?.prepend(capture);
        element?.focus({preventScroll: true});
        return () => capture.remove();
    }, [capture]);

    function point(event: PointerEvent<HTMLDivElement>) {
        const bounds = event.currentTarget.getBoundingClientRect();
        return {x: clamp((event.clientX - bounds.left) / bounds.width), y: clamp((event.clientY - bounds.top) / bounds.height)};
    }

    function extend(event: PointerEvent<HTMLDivElement>) {
        const start = origin.current;
        if (!start || !event.isPrimary) return;
        const end = point(event);
        const width = Math.abs(end.x - start.x), height = Math.abs(end.y - start.y);
        if (width * capture.width < 2 || height * capture.height < 2) return;
        setArea({x: Math.min(start.x, end.x), y: Math.min(start.y, end.y), width, height});
    }

    function adjust(event: KeyboardEvent<HTMLDivElement>) {
        const dx = event.key === 'ArrowLeft' ? -.02 : event.key === 'ArrowRight' ? .02 : 0;
        const dy = event.key === 'ArrowUp' ? -.02 : event.key === 'ArrowDown' ? .02 : 0;
        if (!dx && !dy) return;
        event.preventDefault();
        setArea(current => event.shiftKey ? {...current,
            width: Math.min(1 - current.x, Math.max(.02, current.width + dx)),
            height: Math.min(1 - current.y, Math.max(.02, current.height + dy))} : {...current,
            x: clamp(current.x + dx, 1 - current.width), y: clamp(current.y + dy, 1 - current.height)});
    }

    return <CardInspectionDialog label={t('feedback.select')} className="feedback-picker" close={cancel}>
        <div className="feedback-crop-stage">
            <div ref={surface} className="feedback-crop-frame" tabIndex={0} role="group"
                aria-label={t('feedback.region')} aria-describedby="crop-instructions" onKeyDown={adjust}
                style={{'--capture-ratio': capture.width / capture.height} as CSSProperties}
                onPointerDown={event => {
                    if (!event.isPrimary || event.button !== 0) return;
                    event.currentTarget.setPointerCapture(event.pointerId);
                    origin.current = point(event);
                }} onPointerMove={extend} onPointerUp={event => {extend(event); origin.current = null;}}
                onLostPointerCapture={() => {origin.current = null;}}>
                <div className="feedback-selection" style={{left: `${area.x * 100}%`, top: `${area.y * 100}%`,
                    width: `${area.width * 100}%`, height: `${area.height * 100}%`}}/>
            </div>
        </div>
        <div className="feedback-crop-toolbar">
            <div><strong>{t('feedback.select')}</strong>
                <p id="crop-instructions">{t('feedback.drag')} <span className="feedback-key-hint">{t('feedback.keys')}</span></p></div>
            <div className="feedback-buttons"><button type="button" className="secondary" onClick={cancel}>{t('action.cancel')}</button>
                <button type="button" onClick={() => select(area)}>{t('feedback.use')}</button></div>
        </div>
    </CardInspectionDialog>;
}
