import {createInterface} from 'node:readline';
import {advance, checkFrame, recordingSession} from './playtest_session.mjs';

// One request per frame lets the desktop window control pacing and stop the worker on close.
export async function playFrames(studio, renderPaintPng, destination, observedControls, traceActions) {
  const input = createInterface({input: process.stdin, terminal: false});
  try {
    let previous, recording;
    let previousPaint;
    for await (const line of input) {
      const {events, start, save, note = null} = JSON.parse(line);
      if (start) {
        if (recording) throw new Error('已经开始记录。');
        recording = recordingSession(studio, renderPaintPng, destination, undefined, observedControls, traceActions);
        previous = previousPaint = undefined;
      } else if (previous === undefined) {
        studio.playStart();
      }
      const now = performance.now();
      const elapsed = previous === undefined ? 0 : (now - previous) / 1000;
      previous = now;
      if (recording) {
        recording.submit(elapsed, events, note);
        if (save) {
          recording.finish();
          process.stdout.write('{"saved":true}\n');
          break;
        }
      } else {
        advance(studio, elapsed);
        for (const [type, x, y] of events) {
          studio.playPointer(type, x, y, {observe: false, silent: true});
        }
      }
      const snap = studio.playGet({paint: true, compact: true});
      checkFrame(snap);
      const paint = JSON.stringify([snap.canvasWidth, snap.canvasHeight, snap.paint]);
      if (paint === previousPaint) {
        process.stdout.write('{}\n');
        continue;
      }
      previousPaint = paint;
      const frame = renderPaintPng(snap.paint, snap.canvasWidth, snap.canvasHeight, {background: 'transparent'});
      process.stdout.write(JSON.stringify({width: snap.canvasWidth, height: snap.canvasHeight,
        png: frame.data.toString('base64')}) + '\n');
    }
  } finally {
    input.close();
  }
}
