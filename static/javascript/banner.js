// Banner and landing page: while the pointer is over the banner, the logo tilts to face it, and the green X is a
// spinner with a notch every quarter turn. Moving the pointer round it flicks it into a spin that slowly winds down,
// clicking past the notches, until it stops in one. When the pointer leaves the banner the tilt eases back to rest. How far the logo tilts can
// be set per page with data-max-tilt. It moves even with reduced motion turned on (which Windows does whenever its
// animation effects are off), since it only ever follows the visitor's own hand.
//
// The landing page (data-unlock) is locked until the X has been spun. Every quarter turn it clicks over into the
// next notch counts, whichever way (back and forth over a bump counts too), lighting the characters of the Japanese
// text one at a time: the first takes 1 full turn's worth, the second 1.5 more, and so on (4.5 for the eighth), no
// more than one every quarter of a second. When they're all lit, the banner gets the class "unlocked" and
// fires an "unlock" event. There the X can also be spun with a finger, and the logo tilted with WASD
// or the arrow keys (8 directions), rolling the tilt round in a circle to spin the X; and if nothing has moved for
// 5 seconds, the X gives a little wiggle to show it can turn, then every 3 seconds, until a character has lit.
//
// Wrapped in a function so its names can't clash with nav.js, which shares the page's global scope.
(function () {
	var banner = document.querySelector('.banner');
	if (!banner) {
		return;
	}
	var logo = banner.querySelector('.bannerLogo');
	var cross = banner.querySelector('.bannerCross');
	var glyphs = Array.prototype.slice.call(banner.querySelectorAll('.bannerGlyph'));
	var unlockable = 'unlock' in banner.dataset;

	// The 3D logo (its depth is layers of images already in the page, from build.py) stays hidden (layout.css)
	// until every image of it is loaded and decoded, so it appears whole; if something's slow or broken, it shows
	// anyway after a few seconds. Once it has loaded, it's noted for the rest of the visit (base.html, landing.css)
	function ready() {
		banner.classList.add('depthReady');
	}
	var images = Array.prototype.slice.call(logo.querySelectorAll('img'));
	Promise.all(images.map(function (img) {
		return img.decode().catch(function () {
			// Failed to load (a dropped connection, say): one more go, rather than showing it with a hole in it
			return new Promise(function (resolve) {
				img.addEventListener('load', resolve, { once: true });
				img.addEventListener('error', resolve, { once: true });
				img.src = img.src; // setting it, even to the same address, loads it again
			}).then(function () {
				return img.decode().catch(function () {});
			});
		});
	})).then(function () {
		ready();
		var whole = images.every(function (img) {
			return img.naturalWidth > 0;
		});
		if (whole) {
			try {
				sessionStorage.setItem('logoLoaded', '1');
			} catch (error) {}
		}
	});
	setTimeout(ready, 3000);

	var MAX_TILT = Number(banner.dataset.maxTilt) || 8; // degrees, reached when the pointer is at the banner's edge
	var STRIP_TILT = 0.5; // how much of MAX_TILT it leans by in the banner strip (not the full-screen one)
	var TILT_RATE = 8; // how quickly the tilt catches up, per second
	var FLICK = 7.6; // spin speed (degrees per second) given by each degree the pointer sweeps round the X
	var REACH = 3; // the pointer's full pull lasts this many X-widths out, then fades with distance
	var MAX_SPIN = 1440; // degrees per second
	// Notches every quarter turn, like a clicking dial: a pull towards each square position (degrees per second
	// per second at its strongest), so it slows between notches and speeds up into the next, more obviously the
	// slower it goes. Once it hasn't the energy to get over the next bump, it drops into a notch and stops there.
	var NOTCH = 400;
	// Friction: light once it's slow, so it gets a few slow, clicking turns before stopping (about 2 with these
	// numbers), with drag on top while it's fast so a hard flick doesn't spin for ages
	var FRICTION = 0.3; // per second; lower gives more slow turns
	var SLOW_SPEED = 300; // degrees per second; drag only applies above this
	var DRAG = 0.0015; // extra friction per degree per second over SLOW_SPEED; lower gives more fast turns
	var NOTCH_K = Math.PI / 45; // a quarter turn is a full cycle of the notches' pull
	var BUMP = 2 * NOTCH / NOTCH_K; // the energy needed to get over a bump from the bottom of a notch
	var CAUGHT_DAMPING = 2 * Math.sqrt(NOTCH * NOTCH_K); // once caught: just enough to stop without rocking
	var KEY_SWEEP = 0.35; // the keyboard's tilt only spins the X once it's at least this far over (of the most it tilts)
	var IDLE = 5000; // milliseconds without movement before the X first wiggles
	var WIGGLE_GAP = 3000; // and between wiggles after that, while nothing moves
	var WIGGLE = 14; // degrees either way at the start of a wiggle, which dies away over about a second
	var LIGHT_GAP = 250; // milliseconds: no more than one character lit this often
	var NOTCH_CLEAR = 10; // degrees past the top of a bump before the notch beyond it counts
	var UNLOCK_WAIT = 600; // milliseconds after the last character lights before the page opens up
	var OPEN_TIME = 1400; // milliseconds the banner takes to shrink to the top
	var MAX_FPS = 60; // the most often the logo is redrawn, however fast the screen refreshes

	var pointer = null; // the mouse's position in the window (or a finger's while touching), or null
	var pointerAngle = null; // the pointer's direction from the X's centre at the last move
	var touch = null; // the finger spinning the X, by its pointer id
	var keys = { up: false, down: false, left: false, right: false };
	var keyAngle = null; // the direction the keyboard's tilt pointed last frame
	var tiltX = 0;
	var tiltY = 0;
	var angle = 0; // the X's rotation, in degrees
	var spin = 0; // and how fast it's turning, in degrees per second
	var progress = 0; // degrees turned towards lighting the next character, a quarter turn per notch passed
	var notch = 0; // the notch the X last counted, in quarter turns from where it started
	var lit = 0; // characters lit so far
	var lastLit = -Infinity;
	var opening = null; // when the unlocked banner started shrinking to the top, while it is
	var openingTiltX = 0; // and how far the logo leaned up or down then
	var openingBottom = 0; // and where on the screen the banner's bottom edge will be once it's done
	var lastMoved = performance.now();
	var lastWiggle = -Infinity;
	var wiggleStart = null;
	var wiggleWay = 1;
	var bannerVisible = true;
	var frame = 0;
	var lastTime = 0;
	var nextDraw = 0; // when the next redraw is due

	if (unlockable) {
		if (document.documentElement.classList.contains('landingOpen')) {
			// Unlocked before on this visit (base.html): already open (landing.css), so just catch up with it
			lit = glyphs.length;
			banner.classList.add('unlocked', 'opened');
			history.scrollRestoration = 'auto'; // in case it was locked the last time this history entry was visited
		} else {
			// Locked, so it starts at the top: coming back to it, the browser would otherwise put it back where it
			// was scrolled to, below the banner, with no scrolling back up to it
			history.scrollRestoration = 'manual';
		}
	}

	// The nearest angle to `from` that's the same as `to` for an X, which looks the same every quarter turn
	function nearestQuarter(from, to) {
		var diff = to - from;
		return from + diff - 90 * Math.round(diff / 90);
	}

	function clamp(value, limit) {
		return Math.max(-limit, Math.min(limit, value));
	}

	function shortWay(degrees) {
		return degrees - 360 * Math.round(degrees / 360);
	}

	function crossCentre() {
		var box = cross.getBoundingClientRect();
		return { x: box.left + box.width / 2, y: box.top + box.height / 2, size: box.width };
	}

	// The logo only follows the pointer while it's over the banner: the whole screen on the locked landing page,
	// just the strip at the top on every other page (and once it's unlocked)
	function overBanner() {
		if (!pointer) {
			return false;
		}
		var area = banner.getBoundingClientRect();
		return pointer.x >= area.left && pointer.x <= area.right && pointer.y >= area.top && pointer.y <= area.bottom;
	}

	// Sweeping the pointer round the X pushes it the same way, more strongly the nearer the pointer is
	function flick() {
		if (!overBanner()) {
			pointerAngle = null; // so coming back over the banner doesn't count the way round it went outside
			return;
		}
		var centre = crossCentre();
		var dx = pointer.x - centre.x;
		var dy = pointer.y - centre.y;
		var distance = Math.sqrt(dx * dx + dy * dy);
		if (distance < centre.size / 4) {
			pointerAngle = null; // right on top of the X there's no clear direction
			return;
		}
		var direction = Math.atan2(dy, dx) * 180 / Math.PI;
		if (pointerAngle !== null) {
			var pull = Math.min(1, centre.size * REACH / distance);
			spin = clamp(spin + shortWay(direction - pointerAngle) * FLICK * pull, MAX_SPIN);
		}
		pointerAngle = direction;
	}

	// How far to turn the X (in degrees) for the character after the first `lit`: one full turn for the first,
	// then half a turn more each time
	function turnsFor(lit) {
		return 360 * (1 + lit / 2);
	}

	function keysHeld() {
		return keys.up || keys.down || keys.left || keys.right;
	}

	function moved() {
		lastMoved = performance.now();
		wake();
	}

	// Each notch it clicks over into counts a quarter turn, whichever way it went, so rocking it back and forth over
	// a bump counts just as spinning it round does. Only once it's NOTCH_CLEAR past the top of the bump, so teetering
	// on top of one doesn't count it over and over. Each character needs half a turn more than the last, and lights
	// no sooner than LIGHT_GAP after the one before; all lit unlocks the page
	function count(now) {
		if (!unlockable || lit >= glyphs.length) {
			return;
		}
		var nearest = Math.round(angle / 90);
		if (nearest !== notch && Math.abs(angle - nearest * 90) <= 45 - NOTCH_CLEAR) {
			progress += 90 * Math.abs(nearest - notch);
			notch = nearest;
		}
		if (progress >= turnsFor(lit) && now - lastLit >= LIGHT_GAP) {
			progress -= turnsFor(lit);
			glyphs[lit].classList.add('lit');
			lit++;
			lastLit = now;
			if (lit === glyphs.length) {
				// A moment to see the last one light up, then open: step() eases --open from 0 to 1 over OPEN_TIME,
				// which landing.css turns into the banner shrinking to the top; meanwhile the logo stays level up
				// and down
				setTimeout(function () {
					banner.classList.add('unlocked');
					history.scrollRestoration = 'auto';
					try {
						sessionStorage.setItem('unlocked', '1'); // opens unlocked next time this visit (base.html)
					} catch (error) {}
					opening = performance.now();
					openingTiltX = tiltX;
					// The strip's height, measured off a stand-in sized to it (layout.css works it out from the window)
					var strip = document.createElement('div');
					strip.style.cssText = 'position: absolute; visibility: hidden; height: var(--banner-height);';
					banner.appendChild(strip);
					openingBottom = banner.getBoundingClientRect().top + strip.offsetHeight;
					banner.removeChild(strip);
					banner.dispatchEvent(new CustomEvent('unlock', { bubbles: true }));
					wake();
				}, UNLOCK_WAIT);
			}
		}
	}

	function step(now) {
		frame = 0;
		// On a fast screen, skip frames to stay at MAX_FPS: redrawing the 3D logo's hundred-odd layers is the
		// graphics card's biggest job here, and a skipped frame changes nothing, so it costs it nothing
		// (redraws are due on a steady clock, so on a screen that isn't a multiple of it they still average MAX_FPS)
		if (now < nextDraw - 1) {
			frame = requestAnimationFrame(step);
			return;
		}
		nextDraw = Math.max(nextDraw + 1000 / MAX_FPS, now);
		// Clamped: a long gap (tab in the background) shouldn't jump the X, and the first frame can start just before wake()
		var dt = Math.max(0, Math.min((now - lastTime) / 1000, 1 / 30));
		lastTime = now;

		// Opening up: the banner eases from the full screen to the strip at the top (landing.css reads --open), at
		// this loop's 60 frames a second rather than a CSS transition's full refresh rate
		var opened = null; // how far, 0 to 1, while it's opening
		if (opening !== null) {
			var open = Math.max(0, Math.min(1, (now - opening) / OPEN_TIME)); // the frame can start just before it did
			opened = open < 0.5 ? 4 * open * open * open : 1 - Math.pow(2 - 2 * open, 3) / 2; // slow, fast, slow
		}

		var targetX = 0;
		var targetY = 0;
		if (keysHeld()) {
			// The keys tilt it straight over, the same amount whichever of the 8 directions
			var right = (keys.right ? 1 : 0) - (keys.left ? 1 : 0);
			var down = (keys.down ? 1 : 0) - (keys.up ? 1 : 0);
			var length = Math.sqrt(right * right + down * down) || 1;
			targetY = right / length * MAX_TILT;
			targetX = -down / length * MAX_TILT;
		} else if (overBanner() || (opened !== null && pointer)) {
			// Leaning towards the pointer, all the way over at the banner's edges; only half as far in the banner strip
			// at the top as on the full-screen landing page, going from one to the other as the banner moves up
			var box = logo.getBoundingClientRect();
			var area = banner.getBoundingClientRect();
			var strip = !unlockable || banner.classList.contains('unlocked') ? (opened === null ? 1 : opened) : 0;
			var most = MAX_TILT * (1 + (STRIP_TILT - 1) * strip);
			// As it moves up, the banner slides out from under a pointer lower down the screen than the strip will
			// reach: rather than being dropped the moment the banner's edge passes it, its pull fades out as the banner
			// moves, gone as it arrives
			if (opened !== null && pointer.y > openingBottom) {
				most *= 1 - opened;
			}
			targetY = clamp((pointer.x - (box.left + box.width / 2)) / (area.width / 2), 1) * most;
			targetX = -clamp((pointer.y - (box.top + box.height / 2)) / (area.height / 2), 1) * most;
		}

		var ease = 1 - Math.exp(-TILT_RATE * dt);
		if (opened !== null) {
			// Up and down, it goes from where it leaned as the banner set off to where it'll lean in the strip (level,
			// unless the pointer's in it), in step with the banner, so it arrives there with it; side to side carries
			// on following the pointer
			tiltX = openingTiltX + (targetX - openingTiltX) * opened;
		} else {
			tiltX += (targetX - tiltX) * ease;
		}
		tiltY += (targetY - tiltY) * ease;

		// From the keyboard, the way the logo leans stands in for the pointer: rolling it round in a circle sweeps
		// round the X just as circling the pointer does
		var leanRight = tiltY / MAX_TILT;
		var leanDown = -tiltX / MAX_TILT;
		if (keysHeld() && Math.sqrt(leanRight * leanRight + leanDown * leanDown) >= KEY_SWEEP) {
			var lean = Math.atan2(leanDown, leanRight) * 180 / Math.PI;
			if (keyAngle !== null) {
				spin = clamp(spin + shortWay(lean - keyAngle) * FLICK, MAX_SPIN);
			}
			keyAngle = lean;
		} else {
			keyAngle = null;
		}

		// The notches pull hardest half way between two and not at all at each square position. Its energy (speed,
		// plus height up the current bump) says whether it can still get over the next bump; once it can't, it's
		// caught, and is damped into the notch.
		var energy = spin * spin / 2 + NOTCH / NOTCH_K * (1 - Math.cos(angle * NOTCH_K));
		var damping = energy < BUMP ? CAUGHT_DAMPING : FRICTION + DRAG * Math.max(0, Math.abs(spin) - SLOW_SPEED);
		spin -= NOTCH * Math.sin(angle * NOTCH_K) * dt;
		spin *= Math.exp(-damping * dt);
		angle += spin * dt;
		count(now);

		// The wiggle is only for show: it doesn't move the X's actual angle, so it never counts as a turn
		var wiggle = 0;
		if (wiggleStart !== null) {
			var t = (now - wiggleStart) / 1000;
			wiggle = t < 1.2 ? WIGGLE * wiggleWay * Math.sin(t * 6 * Math.PI) * Math.exp(-t * 3) : 0;
			if (t >= 1.2) {
				wiggleStart = null;
			}
		}

		if (opened !== null) {
			banner.style.setProperty('--open', opened.toFixed(4));
			if (opened >= 1) {
				opening = null;
				banner.classList.add('opened');
			}
		}

		logo.style.transform = 'rotateX(' + tiltX.toFixed(3) + 'deg) rotateY(' + tiltY.toFixed(3) + 'deg)';
		cross.style.rotate = ((angle + wiggle) % 360).toFixed(3) + 'deg';

		var waiting = unlockable && lit < glyphs.length && progress >= turnsFor(lit); // a character still to light
		var settled = opening === null && Math.abs(targetX - tiltX) < 0.01 && Math.abs(targetY - tiltY) < 0.01 && !waiting &&
			wiggleStart === null && Math.abs(nearestQuarter(angle, 0) - angle) < 0.01 && Math.abs(spin) < 0.01;
		if (!settled) {
			wake();
		}
	}

	function wake() {
		if (!frame && bannerVisible) {
			if (!lastTime || performance.now() - lastTime > 100) {
				lastTime = performance.now();
			}
			frame = requestAnimationFrame(step);
		}
	}

	window.addEventListener('pointermove', function (event) {
		if (event.pointerType !== 'touch') {
			pointer = { x: event.clientX, y: event.clientY };
			if (bannerVisible) {
				flick();
			}
			moved();
		} else if (event.pointerId === touch) {
			pointer = { x: event.clientX, y: event.clientY };
			flick();
			moved();
		}
	}, { passive: true });

	// Leaving the window: a mouseout with nowhere it went to
	document.addEventListener('mouseout', function (event) {
		if (!event.relatedTarget) {
			pointer = null;
			pointerAngle = null;
			wake();
		}
	});

	// Scrolling moves the logo under a still pointer
	window.addEventListener('scroll', function () {
		pointerAngle = null; // the X moved, not the pointer: no flick from that
		if (pointer) {
			wake();
		}
	}, { passive: true });

	// Nothing to animate while the banner is scrolled out of view
	new IntersectionObserver(function (entries) {
		bannerVisible = entries[0].isIntersecting;
		wake();
	}).observe(banner);

	if (!unlockable) {
		return;
	}


	// A finger spins the X (landing.css stops the browser using the drag to scroll or zoom); it tilts the logo too
	banner.addEventListener('pointerdown', function (event) {
		if (event.pointerType === 'touch' && touch === null) {
			touch = event.pointerId;
			pointer = { x: event.clientX, y: event.clientY };
			pointerAngle = null;
			flick();
			moved();
		}
	});
	function letGo(event) {
		if (event.pointerId === touch) {
			touch = null;
			pointer = null;
			pointerAngle = null;
			wake();
		}
	}
	window.addEventListener('pointerup', letGo);
	window.addEventListener('pointercancel', letGo);

	// WASD and the arrow keys tilt the logo, until it's unlocked and they go back to scrolling the page
	var KEYS = { w: 'up', arrowup: 'up', s: 'down', arrowdown: 'down', a: 'left', arrowleft: 'left', d: 'right', arrowright: 'right' };
	window.addEventListener('keydown', function (event) {
		var way = KEYS[event.key.toLowerCase()];
		if (way && lit < glyphs.length && !event.ctrlKey && !event.altKey && !event.metaKey) {
			event.preventDefault();
			keys[way] = true;
			moved();
		}
	});
	window.addEventListener('keyup', function (event) {
		var way = KEYS[event.key.toLowerCase()];
		if (way) {
			keys[way] = false;
			wake();
		}
	});
	window.addEventListener('blur', function () {
		keys.up = keys.down = keys.left = keys.right = false;
		wake();
	});

	// Nothing's moved for a while: the X wiggles, to show it can turn, then every few seconds until something
	// moves. Once a character has lit, they've found it, so no more
	setInterval(function () {
		var now = performance.now();
		var gap = lastWiggle > lastMoved ? WIGGLE_GAP : IDLE;
		if (lit === 0 && now - Math.max(lastMoved, lastWiggle) >= gap && Math.abs(spin) < 1) {
			lastWiggle = now;
			wiggleStart = now;
			wiggleWay = -wiggleWay;
			wake();
		}
	}, 250);
})();
