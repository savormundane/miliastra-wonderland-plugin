import {createInterface} from 'node:readline';
import {advance, checkFrame, recordingSession} from './playtest_session.mjs';

// One request per frame lets the desktop window control pacing and stop the worker on close.
// Each answer carries the paint list of a changed screen; the window draws it.
export async function playFrames(play, observedControls, traceActions) {
  const input = createInterface({input: process.stdin, terminal: false});
  const destination = process.argv[3];
  try {
    let previous, recording, previousPaint;
    for await (const line of input) {
      const {events, start, save, note = null} = JSON.parse(line);
      if (start) {
        if (recording) throw new Error('已经开始记录。');
        recording = await recordingSession(play, destination, undefined, observedControls, traceActions);
        previous = previousPaint = undefined;
      } else if (previous === undefined && !recording) {
        await play.start();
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
        advance(play, elapsed);
        for (const [type, x, y] of events) play.pointer(type, x, y, {record: false});
      }
      const snap = play.snapshot({paint: true});
      checkFrame(snap);
      const paint = JSON.stringify([snap.canvasWidth, snap.canvasHeight, snap.paint]);
      if (paint === previousPaint) {
        process.stdout.write('{}\n');
        continue;
      }
      previousPaint = paint;
      process.stdout.write(JSON.stringify({width: snap.canvasWidth, height: snap.canvasHeight, paint: snap.paint}) + '\n');
    }
  } finally {
    input.close();
  }
}
