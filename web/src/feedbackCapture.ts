/** Coordinates relative to the displayed capture, normalized to [0, 1]. */
export interface CropArea {x: number; y: number; width: number; height: number}

const MAX_PNG_BYTES = 2 * 1024 * 1024;

/** Capture the visible viewport in memory. Feedback UI lives outside the game being reported. */
export async function captureTable(): Promise<HTMLCanvasElement> {
    const {default: render} = await import('html2canvas');
    const width = document.documentElement.clientWidth;
    const height = window.innerHeight;
    const canvas = await render(document.body, {
        width, height, x: window.scrollX, y: window.scrollY,
        scale: Math.min(window.devicePixelRatio, 2, 4096 / Math.max(width, height), Math.sqrt(4194304 / (width * height))),
        logging: false,
        // Keep the panel's space so hiding private notes doesn't shift the selected area.
        onclone: copy => {copy.querySelector<HTMLElement>('.player-notes')?.style.setProperty('visibility', 'hidden');},
        // Native collapsed details and visually clipped labels have no painted pixels.
        ignoreElements: element => element.matches('noscript, [hidden], .sr-only, .feedback-dialog, details:not([open]) > :not(summary)') ||
            (element.matches('.workspace-tabs button > span') && getComputedStyle(element).clipPath === 'inset(50%)'),
    });
    // html2canvas sets an inline CSS size. The picker scales its canvas to the available space.
    canvas.style.removeProperty('width');
    canvas.style.removeProperty('height');
    return canvas;
}

/** Bound the encoded file as well as its dimensions, keeping the chosen region at every resolution. */
export function cropPng(source: HTMLCanvasElement, area: CropArea): string {
    const left = Math.round(area.x * source.width);
    const top = Math.round(area.y * source.height);
    const width = Math.max(1, Math.round((area.x + area.width) * source.width) - left);
    const height = Math.max(1, Math.round((area.y + area.height) * source.height) - top);
    const output = document.createElement('canvas');
    output.width = width;
    output.height = height;
    for (;;) {
        const context = output.getContext('2d');
        if (!context) throw new Error('Canvas is unavailable');
        context.drawImage(source, left, top, width, height, 0, 0, output.width, output.height);
        const url = output.toDataURL('image/png');
        if (!url.startsWith('data:image/png;base64,')) throw new Error('PNG encoding failed');
        if (url.length - 'data:image/png;base64,'.length <= Math.floor(MAX_PNG_BYTES / 3) * 4) return url;
        output.width = Math.max(1, Math.floor(output.width * .75));
        output.height = Math.max(1, Math.floor(output.height * .75));
    }
}
