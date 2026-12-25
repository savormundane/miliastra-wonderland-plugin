"""The two kinds of timers: sequences a graph starts, and the clocks of the level that can stand on the screen."""

AGAIN = .04        # a looping sequence starts its next round this much late, as measured in the game


class Sequence:
    """定时器: rings at each of its times, and starts over when it loops."""

    def __init__(self, world, unit, name, times, loops, context=0):
        self.world, self.unit, self.name, self.times, self.loops, self.context = world, unit, name, times, loops, context
        self.round, self.began, self.paused, self.ticks = 0, world.now, None, []
        self._arm()

    def _arm(self):
        gone = self.world.now - self.began
        self.ticks = [self.world.later(self.times[k] - gone, lambda k=k: self._ring(k)) for k in range(len(self.times)) if self.times[k] >= gone - 1e-9]

    def _ring(self, k):
        self.world.emit(self.unit, 83, self.unit, self.unit.guid, self.name, k, self.round, self.context)
        if k == len(self.times) - 1:
            if self.loops and self.times[-1] > 0:
                self.round, self.began = self.round + 1, self.world.now + AGAIN
                self._arm()
            elif self.unit.timers.get(self.name) is self:
                del self.unit.timers[self.name]

    def stop(self):
        for tick in self.ticks:
            tick.cancel()
        self.ticks = []

    def pause(self):
        if self.paused is None:
            self.paused = self.world.now
            self.stop()

    def resume(self):
        if self.paused is not None:
            self.began += self.world.now - self.paused
            self.paused = None
            self.ticks = [self.world.later(self.times[k] - (self.world.now - self.began), lambda k=k: self._ring(k))
                          for k in range(len(self.times)) if self.times[k] > self.world.now - self.began]


class Clock:
    """全局计时器: counts down and rings at zero, or counts up and never rings."""

    def __init__(self, world, unit, name, seconds, down):
        self.world, self.unit, self.name, self.down = world, unit, name, down
        self.held, self.since, self.paused, self.tick = seconds if down else 0.0, world.now, False, None
        self._arm()

    def value(self):
        gone = 0 if self.paused else self.world.now - self.since
        return max(0.0, self.held - gone) if self.down else self.held + gone

    def _arm(self):
        self.stop()
        if self.down and not self.paused:
            self.tick = self.world.later(self.value(), self._ring)

    def _ring(self):
        self.unit.clocks.pop(self.name, None)
        self.world.emit(self.unit, 315, self.unit, self.unit.guid, self.name)

    def stop(self):
        if self.tick:
            self.tick.cancel()
            self.tick = None

    def pause(self):
        self.held, self.paused = self.value(), True
        self.stop()

    def resume(self):
        if self.paused:
            self.since, self.paused = self.world.now, False
            self._arm()

    def add(self, seconds):
        self.held, self.since = max(0.0, self.value() + seconds), self.world.now
        self._arm()
