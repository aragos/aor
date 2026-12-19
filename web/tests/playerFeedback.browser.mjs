import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open, waitForMap} from './browser-support.mjs';

const game = await createGame(3);
const seat = game.links[0];
const initial = await game.snapshot(seat);
const page = await open(process.env.MAP_WEB_URL + seat.path);
const click = selector => page.evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
const captureSelector = '.feedback-crop-frame canvas';
const artifacts = process.env.AOR_BROWSER_ARTIFACTS;

function captureContainsColor(red, green, blue) {
    return page.call((selector, r, g, b) => {
        const canvas = document.querySelector(selector);
        const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
        return pixels.some((v, i) => i % 4 === 0 && v === r && pixels[i+1] === g && pixels[i+2] === b);
    }, captureSelector, red, green, blue);
}

try {
    await page.send('Page.bringToFront');
    await page.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await waitForMap(page, initial);
    await page.fill('.decision-panel input[type=number]', '3');
    await page.evaluate(`window.feedbackRequests = [];
        const original = window.fetch.bind(window);
        window.fetch = async (url, init) => {
            if (!String(url).endsWith('/feedback')) return original(url, init);
            window.feedbackRequests.push(JSON.parse(init.body));
            const response = await original(url, init);
            if (window.feedbackRequests.length === 1 && response.ok) throw new Error('Lost reply');
            return response;
        }; true`);
    assert(await page.evaluate(`document.querySelector('.feedback-entry').getBoundingClientRect().width >= 44`));
    await click('.feedback-entry');
    await page.fill('#feedback-message', 'Please clarify the token preview.');
    const hiddenForCapture = await page.call(async () => {
        const panel = document.querySelector('.feedback-dialog');
        panel.style.backgroundColor = 'rgb(255, 0, 211)';
        panel.querySelector('.feedback-attachment button').click();
        await new Promise(requestAnimationFrame);
        return !panel.checkVisibility({visibilityProperty: true}) &&
            getComputedStyle(panel, '::backdrop').visibility === 'hidden';
    });
    assert(hiddenForCapture, 'The feedback sheet and backdrop disappear before selecting an area');
    await page.wait(`document.querySelector('${captureSelector}')`, 'phone table capture');
    await page.evaluate("document.querySelector('.feedback-dialog').style.removeProperty('background-color')");
    assert.equal(await captureContainsColor(255, 0, 211), false, 'The captured image excludes the feedback panel');
    const hasStrayInk = await page.evaluate(`(() => {
        const pixels = document.querySelector('${captureSelector}').getContext('2d').getImageData(0, 0, 6, 24).data;
        return pixels.some((value,index) => index % 4 === 0 && value < 100);
    })()`);
    assert.equal(hasStrayInk, false, 'The empty page margin is free of hidden fallback text');
    const mapFraction = await page.evaluate(`(() => {
        const canvas = document.querySelector('${captureSelector}');
        const rect = document.querySelector('.world-map').getBoundingClientRect();
        const pixels = canvas.getContext('2d').getImageData(rect.x, rect.y, rect.width, rect.height).data;
        let sea = 0;
        for (let i=0; i<pixels.length; i+=4) {
            if (pixels[i] === 144 && pixels[i+1] === 184 && pixels[i+2] === 203) sea++;
        }
        return sea / (pixels.length / 4);
    })()`);
    assert(mapFraction > .005, 'Rendered SVG map is visible in the local crop preview');
    const frame = await page.evaluate(`document.querySelector('.feedback-crop-frame').getBoundingClientRect().toJSON()`);
    const raster = await page.evaluate(`document.querySelector('${captureSelector}').getBoundingClientRect().toJSON()`);
    assert(Math.abs(frame.width - raster.width) < 1 && Math.abs(frame.height - raster.height) < 1,
        'Displayed screenshot and selection use the same bounds');
    const touch = (type, x, y) => page.send('Input.dispatchTouchEvent', {type, touchPoints: x === undefined ? [] :
        [{x:frame.left + frame.width*x, y:frame.top + frame.height*y}]});
    await touch('touchStart', .25, .24); await touch('touchMove', .55, .44); await touch('touchEnd');
    await page.viewportScreenshot(join(artifacts, 'feedback-phone-selection.png'));
    await page.click('Use this area');
    await page.wait(`document.querySelector('.feedback-attachment img')?.naturalWidth > 0`, 'cropped attachment');
    assert.equal(await page.evaluate("document.querySelector('#feedback-message').value"), 'Please clarify the token preview.');
    assert.equal(await page.evaluate("document.querySelector('#bid').value"), '3', 'The prepared bid survives capture');
    const preview = await page.evaluate(`(() => {const img=document.querySelector('.feedback-attachment img');
        return {width:img.naturalWidth,height:img.naturalHeight,src:img.src};})()`);
    assert(Math.abs(preview.width - 390*.3) <= 3 && Math.abs(preview.height - 844*.2) <= 3,
        `Only the dragged rectangle is attached: ${preview.width}×${preview.height}`);
    await page.viewportScreenshot(join(artifacts, 'feedback-phone-review.png'));
    for (const [index, link] of game.links.entries()) await game.send(link, `bid-capital ${index+1}`);
    await page.click('Send');
    await page.wait(`document.querySelector('.feedback-dialog [role=alert]')?.textContent.includes('Delivery')`, 'recoverable lost reply');
    await page.click('Retry send');
    await page.wait(`document.querySelector('.feedback-receipt')`, 'durable report receipt');
    const requests = await page.evaluate('window.feedbackRequests');
    assert.deepEqual(requests[0], requests[1], 'Retry sends exactly the same report and operation ID');
    assert.equal(requests[0].revision, initial.revision, 'Report uses the revision at opening');
    assert.equal(requests[0].imagePng, preview.src.split(',')[1], 'Only the reviewed PNG leaves the browser');
    assert.deepEqual(Object.keys(requests[0]).sort(), ['imagePng', 'message', 'operationId', 'revision']);

    await page.send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 900, deviceScaleFactor: 1, mobile: false});
    await click('#tab-notes');
    await page.wait("document.querySelector('#player-notes')?.checkVisibility()", 'notes visible');
    await page.fill('#player-notes', 'Private strategy');
    await page.evaluate("document.querySelector('#player-notes').style.backgroundColor = 'rgb(222, 103, 255)'");
    await click('.feedback-entry');
    await page.click('Select screen area');
    await page.wait(`document.querySelector('${captureSelector}')`, 'notes workspace capture');
    assert.equal(await captureContainsColor(222, 103, 255), false, 'Private editor excluded from feedback capture');
    await click('.feedback-crop-toolbar .secondary');
    await click('.feedback-footer .secondary');
    assert.equal(await page.evaluate("document.querySelector('#player-notes').value"), 'Private strategy');

    await click('#tab-advances');
    const scroll = await page.evaluate(`(() => {
        const panel = document.querySelector('#workspace-advances');
        panel.scrollTop = panel.scrollHeight;
        // Mark a real, visible tile to verify the raster includes the scrolled position.
        const tile = panel.querySelector('.advance-category:last-child .advance-control:last-child');
        tile.style.backgroundColor = 'rgb(231, 102, 203)';
        return panel.scrollTop;
    })()`);
    assert(scroll > 0, 'The advance list is scrolled before capture');
    await click('.feedback-entry');
    await page.fill('#feedback-message', 'Question about the advances list.');
    await page.click('Select screen area');
    await page.wait(`document.querySelector('${captureSelector}')`, 'desktop table capture');
    const scrolledTileRendered = await page.evaluate(`(() => {
        const rect = document.querySelector('.advance-category:last-child .advance-control:last-child').getBoundingClientRect();
        const pixels = document.querySelector('${captureSelector}').getContext('2d').getImageData(rect.left, rect.top, rect.width, rect.height).data;
        return pixels.some((value, index) => index % 4 === 0 && value === 231 && pixels[index+1] === 102 && pixels[index+2] === 203);
    })()`);
    assert(scrolledTileRendered, 'Visible scrolled advance is present in the same place in the crop');
    await page.viewportScreenshot(join(artifacts, 'feedback-desktop-selection.png'));
    await page.evaluate(`document.querySelector('.feedback-crop-frame').focus()`);
    const selection = () => page.evaluate(`document.querySelector('.feedback-selection').getBoundingClientRect().toJSON()`);
    const before = await selection();
    await page.send('Input.dispatchKeyEvent', {type:'keyDown', key:'ArrowRight'});
    assert((await selection()).x > before.x, 'Keyboard can move the crop');
    await page.send('Input.dispatchKeyEvent', {type:'keyDown', key:'ArrowLeft', modifiers:8});
    assert((await selection()).width < before.width, 'Shift and arrows resize the crop');
    await page.click('Use this area');
    assert.equal(await page.evaluate(`document.querySelector('#workspace-advances').scrollTop`), scroll);
    const attachment = await page.evaluate("document.querySelector('.feedback-attachment img').src");
    await page.click('Reselect area');
    await page.wait(`document.querySelector('${captureSelector}')`, 'replacement capture');
    await click('.feedback-crop-toolbar .secondary');
    assert(await page.evaluate("document.querySelector('.feedback-dialog').checkVisibility({visibilityProperty: true})"));
    assert.equal(await page.evaluate("document.activeElement.textContent"), 'Reselect area');
    assert.equal(await page.evaluate("document.querySelector('.feedback-attachment img').src"), attachment);
    await page.click('Remove image');
    await page.click('Send');
    await page.wait(`document.querySelector('.feedback-receipt')`, 'message and log sent without an image');
    assert.equal(await page.evaluate(`'imagePng' in window.feedbackRequests.at(-1)`), false);
} finally {
    page.ws.close();
    await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
}
