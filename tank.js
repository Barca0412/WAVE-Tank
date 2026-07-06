// WAVEMaker — Agent Tank
// Structure: PARAMS (evolver-tunable) | STATE (cross-tick) | onIdle | helpers.
// Do NOT rename onIdle or PARAMS — external tools depend on both.

var PARAMS = {
  stunManhattan: 5,          // enemy Manhattan <= this triggers me.stun()
  dodgeRange: 10,            // dodge visible bullet within this many tiles
  ambushMemoryFrames: 12,    // frames after enemy vanished to still expect ambush
  ambushMaxDistance: 12,     // max Manhattan to last-known enemy to trigger sidestep
  bombManhattan: 2,          // enemy within this + aligned + escape route -> throwBomb
  blindFireMemoryFrames: 3,  // fire toward _lastEnemyPos if it disappeared within this window
  ownBombExpiryFrames: 12,   // frames after throwBomb where BFS avoids own blast
  grassLurkerThreshold: 8,   // total invisible frames after which we treat opp as camper
  grassLurkerDodgeBoost: 4,  // extra dodge range when facing a suspected camper
  threatMemoryFrames: 2,     // keep sidestepping N frames after last seen threat on our axis
  starRaceGiveUpMargin: 3,   // if enemy is closer to star by this much, abandon race
  closeQuartersSidestepDist: 2,  // when needing to turn to fire, sidestep first if enemy Manhattan <= this
  threatAxisAvoidFrames: 6   // don't route BFS goals back onto a recently threatened axis (long bullets)
};

// Cross-tick state (module-level; the sandbox preserves top-level vars).
var _ownBombPos = null;
var _ownBombExpiresAt = 0;
var _lastEnemyPos = null;
var _lastEnemyFrame = -1000;

// L1 opponent model — passive counters. One safe adaptive read (dynamicDodgeRange).
var _oppInvisibleFrames = 0;
var _oppShotsSeen = 0;
var _oppLastBulletFrame = -1000;
var _oppSkillsSeen = 0;

// Threat memory — remembers a bullet's position for a few frames after it
// leaves our vision cone (crucial against opponents who exploit the 90° edge).
var _lastThreatPos = null;
var _lastThreatFrame = -1000;

function onIdle(me, enemy, game) {
  var myPos = me.tank.position;
  var myDir = me.tank.direction;
  var map = game.map;
  var enemyTank = enemy.tank;
  var enemyBullet = enemy.bullet;
  var myBullet = me.bullet;
  var frame = game.frames || 0;

  updateState(enemy, frame);

  if (me.status && me.status.canActThisFrame === false) return;

  if (enemyBullet && shouldDodgeBullet(myPos, enemyBullet)) {
    _lastThreatPos = [enemyBullet.position[0], enemyBullet.position[1]];
    _lastThreatFrame = frame;
    if (sidestep(me, myDir, myPos, map, enemyBullet.position)) return;
  }

  // Threat memory: keep sidestepping while on the last-seen threat axis,
  // even if the bullet is briefly out of our forward 90° cone.
  // Note: we DON'T clear _lastThreatPos when off-axis — the bullet is still
  // flying and we mustn't route our BFS goal back through its lane.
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

  if (!enemyTank && !myBullet && _lastEnemyPos
      && _oppInvisibleFrames >= 2
      && _oppInvisibleFrames <= PARAMS.blindFireMemoryFrames
      && canShoot(myPos, _lastEnemyPos, map)) {
    var blindDir = directionTo(myPos, _lastEnemyPos);
    if (myDir === blindDir) me.fire();
    else me.turn(turnDirection(myDir, blindDir));
    return;
  }

  if (!enemyTank && _lastEnemyPos && frame - _lastEnemyFrame <= PARAMS.ambushMemoryFrames
      && sameLine(myPos, _lastEnemyPos)
      && manhattan(myPos, _lastEnemyPos) <= PARAMS.ambushMaxDistance) {
    if (sidestep(me, myDir, myPos, map, _lastEnemyPos)) return;
  }

  if (enemyTank && enemyDebuffed(enemy)) {
    if (!myBullet && canShoot(myPos, enemyTank.position, map)) {
      var td0 = directionTo(myPos, enemyTank.position);
      if (myDir === td0) me.fire();
      else me.turn(turnDirection(myDir, td0));
      return;
    }
    if (canBombEnemy(me, myPos, enemyTank.position, map)) {
      me.throwBomb();
      _ownBombPos = [myPos[0], myPos[1]];
      _ownBombExpiresAt = frame + PARAMS.ownBombExpiryFrames;
      return;
    }
    var chase = nextStep(myPos, enemyTank.position, map);
    if (chase && !inOwnBombDanger(chase)) {
      moveToward(me, myDir, myPos, chase);
      return;
    }
  }

  if (enemyTank
      && me.skill && me.skill.type === "stun"
      && me.skill.remainingCooldownFrames === 0
      && manhattan(myPos, enemyTank.position) <= PARAMS.stunManhattan
      && !hasDebuff(enemy, "stun")
      && !hasDebuff(enemy, "freeze")) {
    me.stun();
    return;
  }

  if (enemyTank && !myBullet && canShoot(myPos, enemyTank.position, map)) {
    var td = directionTo(myPos, enemyTank.position);
    if (myDir === td) {
      me.fire();
      return;
    }
    // Turning takes 1-2 frames; at close range enemy will fire first.
    // Sidestep off axis to escape their next shot before turning to engage.
    if (manhattan(myPos, enemyTank.position) <= PARAMS.closeQuartersSidestepDist
        && sidestep(me, myDir, myPos, map, enemyTank.position)) {
      return;
    }
    me.turn(turnDirection(myDir, td));
    return;
  }

  if (myBullet && enemyTank && sameLine(myPos, enemyTank.position)) {
    if (sidestep(me, myDir, myPos, map, enemyTank.position)) return;
  }

  var goal = game.star;
  // Star race hopelessness: if enemy is much closer, they'll collect first and
  // we'll arrive right in their firing lane. Better to hunt them directly.
  if (goal && enemyTank) {
    var myDist = manhattan(myPos, goal);
    var enemyDist = manhattan(enemyTank.position, goal);
    if (enemyDist + PARAMS.starRaceGiveUpMargin <= myDist) {
      goal = enemyTank.position;
    }
  }
  if (!goal && enemyTank) goal = enemyTank.position;

  var next = goal && nextStep(myPos, goal, map);
  if (next && inOwnBombDanger(next)) {
    if (sidestep(me, myDir, myPos, map, _ownBombPos)) return;
    next = null;
  }
  // Don't step onto a still-dangerous threat axis — bullet may still be flying.
  if (next && _lastThreatPos && frame - _lastThreatFrame <= PARAMS.threatAxisAvoidFrames) {
    if (next[0] === _lastThreatPos[0] || next[1] === _lastThreatPos[1]) {
      return;  // idle one frame, wait for the bullet lane to clear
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

function updateState(enemy, frame) {
  if (_ownBombPos && frame >= _ownBombExpiresAt) _ownBombPos = null;
  if (enemy.tank) {
    _lastEnemyPos = [enemy.tank.position[0], enemy.tank.position[1]];
    _lastEnemyFrame = frame;
    _oppInvisibleFrames = 0;  // reset consecutive-invisible streak
  } else {
    _oppInvisibleFrames++;
  }
  if (enemy.bullet && frame > _oppLastBulletFrame + 1) {
    _oppShotsSeen++;
    _oppLastBulletFrame = frame;
  }
  if (enemy.effects && enemy.effects.self && enemy.effects.self.remainingFrames > 0) {
    _oppSkillsSeen++;
  }
}

function dynamicDodgeRange() {
  if (_oppInvisibleFrames >= PARAMS.grassLurkerThreshold) {
    return PARAMS.dodgeRange + PARAMS.grassLurkerDodgeBoost;
  }
  return PARAMS.dodgeRange;
}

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

function sameLine(a, b) {
  return a[0] === b[0] || a[1] === b[1];
}

function sidestep(me, myDir, myPos, map, dangerPos) {
  var perp;
  if (dangerPos) {
    perp = (dangerPos[0] === myPos[0]) ? ["left", "right"] : ["up", "down"];
  } else {
    perp = (myDir === "up" || myDir === "down") ? ["left", "right"] : ["up", "down"];
  }
  // Sort by turn cost from current facing: 0-turn (already facing) > 1-turn > 2-turn.
  // Bullets move 2 tiles/tick, so shaving a single frame off sidestep saves a life.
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
  // Only need one perpendicular open tile — 10 frames is plenty to retreat further.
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

function manhattan(a, b) {
  return Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]);
}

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

function tileAt(pos, map) {
  return map[pos[0]] && map[pos[0]][pos[1]];
}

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
