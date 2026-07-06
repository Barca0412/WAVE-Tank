// WAVEMaker — Agent Tank (raid branch)
// Adapted from main-branch tank.js: only the target/threat selection layer
// changes to handle game.enemies[] and game.visibleBullets[].
// All physics helpers (canShoot, BFS, sidestep, ...) are identical to 1v1.

var PARAMS = {
  stunManhattan: 5,
  dodgeRange: 10,
  ambushMemoryFrames: 12,
  ambushMaxDistance: 12,
  bombManhattan: 2,
  ownBombExpiryFrames: 12,
  grassLurkerThreshold: 8,
  grassLurkerDodgeBoost: 4,
  blindFireMemoryFrames: 3,
  threatMemoryFrames: 2,
  starRaceGiveUpMargin: 3,
  closeQuartersSidestepDist: 2,
  threatAxisAvoidFrames: 6
};

var _ownBombPos = null;
var _ownBombExpiresAt = 0;
var _lastEnemyPos = null;
var _lastEnemyFrame = -1000;

var _oppInvisibleFrames = 0;
var _oppShotsSeen = 0;
var _oppLastBulletFrame = -1000;

var _lastThreatPos = null;
var _lastThreatFrame = -1000;

function onIdle(me, enemy, game) {
  var myPos = me.tank.position;
  var myDir = me.tank.direction;
  var map = game.map;
  var myBullet = me.bullet;
  var frame = game.frames || 0;

  var primary = pickPrimaryEnemy(me, enemy, game, myPos);
  var primaryTank = primary && primary.tank;
  var threatBullet = pickThreatBullet(myPos, game.visibleBullets || [], myBullet);

  updateStateRaid(primary, threatBullet, frame);

  if (me.status && me.status.canActThisFrame === false) return;

  // Instant fire: 0-turn shot ready — preempts everything including dodge.
  // We're already aimed, firing costs 1 frame, and a bullet in flight is
  // one less bullet the enemy has to survive.
  if (!myBullet) {
    var instantTarget = pickInstantShotTarget(myPos, myDir, game.enemies || [], map);
    if (instantTarget) {
      me.fire();
      return;
    }
  }

  if (threatBullet && shouldDodgeBullet(myPos, threatBullet)) {
    _lastThreatPos = [threatBullet.position[0], threatBullet.position[1]];
    _lastThreatFrame = frame;
    if (sidestep(me, myDir, myPos, map, threatBullet.position)) return;
  }

  if (_lastThreatPos && frame - _lastThreatFrame <= PARAMS.threatMemoryFrames) {
    var stillOnAxis = _lastThreatPos[0] === myPos[0] || _lastThreatPos[1] === myPos[1];
    if (stillOnAxis) {
      if (sidestep(me, myDir, myPos, map, _lastThreatPos)) return;
    }
  }
  if (_lastThreatPos && frame - _lastThreatFrame > PARAMS.threatAxisAvoidFrames) {
    _lastThreatPos = null;
  }

  if (game.bombs && game.bombs.length) {
    if (escapeBomb(me, myDir, myPos, game.bombs, map)) return;
  }

  if (!primaryTank && !myBullet && _lastEnemyPos
      && _oppInvisibleFrames >= 2
      && _oppInvisibleFrames <= PARAMS.blindFireMemoryFrames
      && canShoot(myPos, _lastEnemyPos, map)) {
    var blindDir = directionTo(myPos, _lastEnemyPos);
    if (myDir === blindDir) me.fire();
    else me.turn(turnDirection(myDir, blindDir));
    return;
  }

  if (!primaryTank && _lastEnemyPos && frame - _lastEnemyFrame <= PARAMS.ambushMemoryFrames
      && sameLine(myPos, _lastEnemyPos)
      && manhattan(myPos, _lastEnemyPos) <= PARAMS.ambushMaxDistance) {
    if (sidestep(me, myDir, myPos, map, _lastEnemyPos)) return;
  }

  if (primaryTank && enemyDebuffed(primary)) {
    if (!myBullet && canShoot(myPos, primaryTank.position, map)) {
      var td0 = directionTo(myPos, primaryTank.position);
      if (myDir === td0) me.fire();
      else me.turn(turnDirection(myDir, td0));
      return;
    }
    if (canBombEnemy(me, myPos, primaryTank.position, map)) {
      me.throwBomb();
      _ownBombPos = [myPos[0], myPos[1]];
      _ownBombExpiresAt = frame + PARAMS.ownBombExpiryFrames;
      return;
    }
    var chase = nextStep(myPos, primaryTank.position, map);
    if (chase && !inOwnBombDanger(chase)) {
      moveToward(me, myDir, myPos, chase);
      return;
    }
  }

  // Turn-then-fire: an aligned enemy exists but we need one turn first.
  // Placed BEFORE Stun so Stun cooldown isn't spent when a plain shot would do.
  var shotTarget = pickShotTarget(myPos, game.enemies || (primary ? [primary] : []), map);
  if (shotTarget && !myBullet) {
    var td = directionTo(myPos, shotTarget.tank.position);
    if (myDir === td) {
      me.fire();
      return;
    }
    if (manhattan(myPos, shotTarget.tank.position) <= PARAMS.closeQuartersSidestepDist
        && sidestep(me, myDir, myPos, map, shotTarget.tank.position)) {
      return;
    }
    me.turn(turnDirection(myDir, td));
    return;
  }

  if (primaryTank
      && me.skill && me.skill.type === "stun"
      && me.skill.remainingCooldownFrames === 0
      && manhattan(myPos, primaryTank.position) <= PARAMS.stunManhattan
      && !hasDebuff(primary, "stun")
      && !hasDebuff(primary, "freeze")) {
    me.stun();
    return;
  }

  if (myBullet && primaryTank && sameLine(myPos, primaryTank.position)) {
    if (sidestep(me, myDir, myPos, map, primaryTank.position)) return;
  }

  var goal = game.star;
  if (goal && primaryTank) {
    var myDist = manhattan(myPos, goal);
    var enemyDist = manhattan(primaryTank.position, goal);
    if (enemyDist + PARAMS.starRaceGiveUpMargin <= myDist) {
      goal = primaryTank.position;
    }
  }
  if (!goal && primaryTank) goal = primaryTank.position;

  var next = goal && nextStep(myPos, goal, map);
  if (next && inOwnBombDanger(next)) {
    if (sidestep(me, myDir, myPos, map, _ownBombPos)) return;
    next = null;
  }
  if (next && _lastThreatPos && frame - _lastThreatFrame <= PARAMS.threatAxisAvoidFrames) {
    if (next[0] === _lastThreatPos[0] || next[1] === _lastThreatPos[1]) {
      return;
    }
  }
  if (next) {
    moveToward(me, myDir, myPos, next);
    return;
  }

  if (goal) {
    var moundStep = nextStepWithMounds(myPos, goal, map);
    if (moundStep) {
      if (tileAt(moundStep, map) === "m") {
        var breakDir = directionTo(myPos, moundStep);
        if (myBullet) return;
        if (myDir === breakDir) me.fire();
        else me.turn(turnDirection(myDir, breakDir));
        return;
      }
      moveToward(me, myDir, myPos, moundStep);
      return;
    }
  }

  patrol(me, myDir, myPos, map);
}

// ---- Multi-target selection (only new logic vs main branch) --------------

function pickPrimaryEnemy(me, enemy, game, myPos) {
  var candidates = [];
  var raw = game.enemies || [];
  for (var i = 0; i < raw.length; i++) {
    var u = raw[i];
    if (!u || !u.tank || !u.tank.position) continue;
    if (u.status && u.status !== "alive") continue;
    candidates.push(u);
  }
  if (candidates.length === 0 && enemy && enemy.tank && enemy.tank.position) {
    candidates.push(enemy);
  }
  if (candidates.length === 0) return null;

  var best = null;
  var bestD = 1e9;
  for (var j = 0; j < candidates.length; j++) {
    var d = manhattan(myPos, candidates[j].tank.position);
    if (d < bestD) { bestD = d; best = candidates[j]; }
  }
  return best;
}

function pickShotTarget(myPos, enemies, map) {
  var best = null;
  var bestD = 1e9;
  for (var i = 0; i < enemies.length; i++) {
    var u = enemies[i];
    if (!u || !u.tank || !u.tank.position) continue;
    if (u.status && u.status !== "alive") continue;
    if (!canShoot(myPos, u.tank.position, map)) continue;
    var d = manhattan(myPos, u.tank.position);
    if (d < bestD) { bestD = d; best = u; }
  }
  return best;
}

function pickInstantShotTarget(myPos, myDir, enemies, map) {
  // Same as pickShotTarget but additionally requires we're already facing the
  // target, so the shot fires this frame with no turn overhead.
  var best = null;
  var bestD = 1e9;
  for (var i = 0; i < enemies.length; i++) {
    var u = enemies[i];
    if (!u || !u.tank || !u.tank.position) continue;
    if (u.status && u.status !== "alive") continue;
    if (directionTo(myPos, u.tank.position) !== myDir) continue;
    if (!canShoot(myPos, u.tank.position, map)) continue;
    var d = manhattan(myPos, u.tank.position);
    if (d < bestD) { bestD = d; best = u; }
  }
  return best;
}

function pickThreatBullet(myPos, bullets, myBullet) {
  var myPosStr = myBullet && myBullet.position
    ? myBullet.position[0] + "," + myBullet.position[1]
    : null;
  var best = null;
  var bestD = 1e9;
  for (var i = 0; i < bullets.length; i++) {
    var b = bullets[i];
    if (!b || !b.position) continue;
    // Skip our own bullet if we can identify it by position match.
    if (myPosStr && b.position[0] + "," + b.position[1] === myPosStr) continue;
    if (b.position[0] !== myPos[0] && b.position[1] !== myPos[1]) continue;
    var d = manhattan(myPos, b.position);
    if (d > 0 && d < bestD) { bestD = d; best = b; }
  }
  return best;
}

function updateStateRaid(primary, threatBullet, frame) {
  if (_ownBombPos && frame >= _ownBombExpiresAt) _ownBombPos = null;
  if (primary && primary.tank && primary.tank.position) {
    _lastEnemyPos = [primary.tank.position[0], primary.tank.position[1]];
    _lastEnemyFrame = frame;
    _oppInvisibleFrames = 0;
  } else {
    _oppInvisibleFrames++;
  }
  if (threatBullet && frame > _oppLastBulletFrame + 1) {
    _oppShotsSeen++;
    _oppLastBulletFrame = frame;
  }
}

function dynamicDodgeRange() {
  if (_oppInvisibleFrames >= PARAMS.grassLurkerThreshold) {
    return PARAMS.dodgeRange + PARAMS.grassLurkerDodgeBoost;
  }
  return PARAMS.dodgeRange;
}

// ---- Everything below is identical to tank.js -----------------------------

function shouldDodgeBullet(myPos, bullet) {
  if (!bullet || !bullet.position) return false;
  var bp = bullet.position;
  var range = dynamicDodgeRange();
  if (bp[0] === myPos[0]) {
    var dy = Math.abs(bp[1] - myPos[1]);
    return dy > 0 && dy <= range;
  }
  if (bp[1] === myPos[1]) {
    var dx = Math.abs(bp[0] - myPos[0]);
    return dx > 0 && dx <= range;
  }
  return false;
}

function sameLine(a, b) { return a[0] === b[0] || a[1] === b[1]; }

function sidestep(me, myDir, myPos, map, dangerPos) {
  var perp;
  if (dangerPos) {
    perp = (dangerPos[0] === myPos[0]) ? ["left", "right"] : ["up", "down"];
  } else {
    perp = (myDir === "up" || myDir === "down") ? ["left", "right"] : ["up", "down"];
  }
  perp.sort(function(a, b) { return turnCost(myDir, a) - turnCost(myDir, b); });
  for (var i = 0; i < perp.length; i++) {
    var next = add(myPos, delta(perp[i]));
    if (isOpen(next, map)) {
      if (myDir === perp[i]) me.go();
      else me.turn(turnDirection(myDir, perp[i]));
      return true;
    }
  }
  return false;
}

function turnCost(currentDir, targetDir) {
  if (currentDir === targetDir) return 0;
  var dirs = ["up", "right", "down", "left"];
  var diff = Math.abs(dirs.indexOf(currentDir) - dirs.indexOf(targetDir));
  return diff > 2 ? 4 - diff : diff;
}

function escapeBomb(me, myDir, myPos, bombs, map) {
  var danger = null;
  for (var i = 0; i < bombs.length; i++) {
    var bp = bombs[i].position || bombs[i];
    if (!bp) continue;
    var dx = bp[0] - myPos[0], dy = bp[1] - myPos[1];
    if (dx === 0 && Math.abs(dy) <= 2) { danger = bp; break; }
    if (dy === 0 && Math.abs(dx) <= 2) { danger = bp; break; }
  }
  if (!danger) return false;
  var options;
  if (danger[0] === myPos[0]) options = ["left", "right", "up", "down"];
  else options = ["up", "down", "left", "right"];
  for (var j = 0; j < options.length; j++) {
    var d = options[j];
    var next = add(myPos, delta(d));
    if (!isOpen(next, map)) continue;
    var goodAxis = (danger[0] === myPos[0] && next[0] !== myPos[0])
                || (danger[1] === myPos[1] && next[1] !== myPos[1]);
    if (goodAxis) {
      if (myDir === d) me.go();
      else me.turn(turnDirection(myDir, d));
      return true;
    }
  }
  return false;
}

function hasDebuff(entity, type) {
  return entity && entity.effects && entity.effects.debuff
      && entity.effects.debuff.type === type
      && entity.effects.debuff.remainingFrames > 0;
}

function enemyDebuffed(enemy) {
  return hasDebuff(enemy, "stun") || hasDebuff(enemy, "freeze") || hasDebuff(enemy, "poison");
}

function canBombEnemy(me, myPos, enemyPos, map) {
  var status = me.status || {};
  if (status.bombCooldownFrames && status.bombCooldownFrames > 0) return false;
  if (status.bombActive) return false;
  if (_ownBombPos) return false;
  if (!sameLine(myPos, enemyPos)) return false;
  if (manhattan(myPos, enemyPos) > PARAMS.bombManhattan) return false;
  var perp = (myPos[0] === enemyPos[0]) ? ["left", "right"] : ["up", "down"];
  for (var i = 0; i < perp.length; i++) {
    if (isOpen(add(myPos, delta(perp[i])), map)) return true;
  }
  return false;
}

function inOwnBombDanger(pos) {
  if (!_ownBombPos) return false;
  var dx = pos[0] - _ownBombPos[0];
  var dy = pos[1] - _ownBombPos[1];
  if (dx === 0 && Math.abs(dy) <= 2) return true;
  if (dy === 0 && Math.abs(dx) <= 2) return true;
  return false;
}

function manhattan(a, b) { return Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]); }

function moveToward(me, currentDir, from, to) {
  var dir = directionTo(from, to);
  if (currentDir === dir) me.go();
  else me.turn(turnDirection(currentDir, dir));
}

function patrol(me, currentDir, position, map) {
  var forward = add(position, delta(currentDir));
  if (isOpen(forward, map)) me.go();
  else me.turn("right");
}

function nextStep(start, goal, map) {
  var queue = [{ pos: start, first: null }];
  var seen = {};
  seen[key(start)] = true;
  for (var head = 0; head < queue.length; head++) {
    var item = queue[head];
    if (samePos(item.pos, goal)) return item.first;
    var dirs = ["up", "right", "down", "left"];
    for (var i = 0; i < dirs.length; i++) {
      var next = add(item.pos, delta(dirs[i]));
      var k = key(next);
      if (seen[k] || !isOpen(next, map)) continue;
      seen[k] = true;
      queue.push({ pos: next, first: item.first || next });
    }
  }
  return null;
}

function nextStepWithMounds(start, goal, map) {
  var queue = [{ pos: start, first: null }];
  var seen = {};
  seen[key(start)] = true;
  for (var head = 0; head < queue.length; head++) {
    var item = queue[head];
    if (samePos(item.pos, goal)) return item.first;
    var dirs = ["up", "right", "down", "left"];
    for (var i = 0; i < dirs.length; i++) {
      var next = add(item.pos, delta(dirs[i]));
      var k = key(next);
      var t = map[next[0]] && map[next[0]][next[1]];
      if (seen[k] || !t || t === "x") continue;
      seen[k] = true;
      queue.push({ pos: next, first: item.first || next });
    }
  }
  return null;
}

function tileAt(pos, map) { return map[pos[0]] && map[pos[0]][pos[1]]; }

function canShoot(a, b, map) {
  if (a[0] !== b[0] && a[1] !== b[1]) return false;
  var dir = directionTo(a, b);
  var step = delta(dir);
  var pos = add(a, step);
  while (!samePos(pos, b)) {
    if (!isOpen(pos, map)) return false;
    pos = add(pos, step);
  }
  return true;
}

function directionTo(a, b) {
  if (b[0] > a[0]) return "right";
  if (b[0] < a[0]) return "left";
  if (b[1] > a[1]) return "down";
  return "up";
}

function turnDirection(currentDir, targetDir) {
  var dirs = ["up", "right", "down", "left"];
  var current = dirs.indexOf(currentDir);
  var target = dirs.indexOf(targetDir);
  if (current < 0 || target < 0) return "right";
  var diff = (target - current + 4) % 4;
  return diff === 3 ? "left" : "right";
}

function delta(dir) {
  if (dir === "up") return [0, -1];
  if (dir === "right") return [1, 0];
  if (dir === "down") return [0, 1];
  return [-1, 0];
}

function add(pos, d) { return [pos[0] + d[0], pos[1] + d[1]]; }

function isOpen(pos, map) {
  return map[pos[0]] && map[pos[0]][pos[1]] && map[pos[0]][pos[1]] !== "x" && map[pos[0]][pos[1]] !== "m";
}

function samePos(a, b) { return a[0] === b[0] && a[1] === b[1]; }

function key(pos) { return pos[0] + "," + pos[1]; }
