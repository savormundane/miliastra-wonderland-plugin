import {createInterface} from 'node:readline';

// One request per frame lets the desktop window control pacing and stop the worker on close.
export async function playFrames(studio, renderPaintPng) {
  const input = createInterface({input: process.stdin, terminal: false});
  try {
    studio.playStart();
    let previous = performance.now();
    let previousPaint;
    for await (const line of input) {
      const {events} = JSON.parse(line);
      const now = performance.now();
      let elapsed = Math.min((now - previous) / 1000, 0.25);
      previous = now;
      while (elapsed > 0) {
        const dt = Math.min(1 / 30, elapsed);
        studio.playStep(dt, {observe: false});
        elapsed -= dt;
      }
      for (const [type, x, y] of events) {
        studio.playPointer(type, x, y, {observe: false, silent: true});
      }
      const snap = studio.playGet({paint: true});
      const error = snap.mountError || snap.logs.find(log => log.level === 'lua-error')?.text;
      if (error) throw new Error(error);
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
