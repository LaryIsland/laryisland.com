// Gallery on mod pages: a row of slides, one in the middle with the edges of its neighbours showing either side,
// going round and round: after the last comes the first again. Clicking a neighbour, or the chevron over it,
// scrolls it to the middle; so do the arrow keys, and swiping or scrolling sideways snaps from one to the next
// (mod.css). Without JavaScript it's the same row, end to end, scrolled with its scrollbar.
//
// Going round: the slides are shown in a different order (CSS order, so none of them actually moves in the page,
// which would reload the video) to keep the one in the middle in the middle of the row, with as many either side
// of it. Whenever it settles, the row's turned round to match, with the scroll moved by as much the other way, so
// nothing on screen moves.
//
// The scrolling is animated here rather than left to the browser's smooth scrolling, which reduced motion turns
// off (as Windows does whenever its animation effects are off): it only ever moves when asked to.
var CHEVRON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>';
var SLIDE_TIME = 450; // milliseconds to scroll to the next slide

document.querySelectorAll('.gallery').forEach(function (gallery) {
	var track = gallery.querySelector('.galleryTrack');
	var slides = Array.prototype.slice.call(track.querySelectorAll('.gallerySlide')); // in the page's order
	var shown = slides.slice(); // in the order they're shown in
	var middle = Math.floor(slides.length / 2);
	var current = track.querySelector('.gallerySlide.current') || slides[0];
	var settle = 0;
	var sliding = null; // the slide being scrolled to: { slide, from, to, start, frame }

	function centre(slide) {
		return slide.offsetLeft - (track.clientWidth - slide.offsetWidth) / 2;
	}

	// Turns the row round so this slide's in the middle of it, moving the scroll (and any slide under way) by as
	// much as the slide moved, so it stays exactly where it is on screen. Set from where it was rather than added
	// to where it is: the browser may already have scrolled after the snapped slide itself
	function turnTo(slide) {
		var scrolled = track.scrollLeft;
		var before = slide.offsetLeft;
		var at = slides.indexOf(slide);
		track.classList.add('gallerySliding'); // no snapping in between
		shown = slides.map(function (_, place) {
			return slides[(at - middle + place + slides.length) % slides.length];
		});
		shown.forEach(function (each, place) {
			each.style.order = place;
		});
		var shift = slide.offsetLeft - before;
		track.scrollLeft = scrolled + shift;
		if (sliding) {
			sliding.from += shift;
			sliding.to += shift;
		} else {
			track.classList.remove('gallerySliding');
		}
	}

	function setCurrent(slide) {
		if (slide === current) {
			return;
		}
		// A video moved away from is paused
		var video = current.querySelector('iframe');
		if (video && video.contentWindow) {
			video.contentWindow.postMessage(JSON.stringify({ event: 'command', func: 'pauseVideo', args: '' }), '*');
		}
		current.classList.remove('current');
		slide.classList.add('current');
		current = slide;
	}

	function stopSliding() {
		if (sliding) {
			cancelAnimationFrame(sliding.frame);
			sliding = null;
		}
		track.classList.remove('gallerySliding');
	}

	// Eases the slide into the middle. Snapping's off meanwhile (mod.css), or it'd snap back after each frame's step
	function show(slide, smooth) {
		stopSliding();
		if (smooth === false) {
			turnTo(slide);
			track.scrollLeft = centre(slide);
			setCurrent(slide);
			return;
		}
		track.classList.add('gallerySliding');
		sliding = { slide: slide, from: track.scrollLeft, to: centre(slide), start: performance.now() };
		sliding.frame = requestAnimationFrame(function frame(now) {
			var t = Math.max(0, Math.min(1, (now - sliding.start) / SLIDE_TIME));
			var eased = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(2 - 2 * t, 3) / 2; // slow, fast, slow
			track.scrollLeft = sliding.from + (sliding.to - sliding.from) * eased;
			if (t < 1) {
				sliding.frame = requestAnimationFrame(frame);
			} else {
				var landed = sliding.slide;
				stopSliding();
				setCurrent(landed);
				turnTo(landed);
			}
		});
	}

	// One slide along from the one it's on, or heading for (so quick clicks add up), going round at the ends
	function step(by) {
		var from = sliding ? sliding.slide : current;
		turnTo(from);
		show(shown[middle + by] || shown[(middle + by + shown.length) % shown.length]);
	}

	// Scrolling it yourself takes over from a slide that's under way
	['wheel', 'touchstart'].forEach(function (type) {
		track.addEventListener(type, stopSliding, { passive: true });
	});

	// The slide nearest the middle is the current one
	function update() {
		settle = 0;
		var mid = track.scrollLeft + track.clientWidth / 2;
		setCurrent(slides.reduce(function (best, slide) {
			var distance = Math.abs(slide.offsetLeft + slide.offsetWidth / 2 - mid);
			return distance < best.distance ? { slide: slide, distance: distance } : best;
		}, { slide: current, distance: Infinity }).slide);
	}

	// Come to rest after being scrolled by hand: turned round to match (scrollend, where there is one; otherwise a
	// moment after the last scroll)
	var restTimer = 0;
	function rest() {
		if (!sliding) {
			update();
			turnTo(current);
		}
	}
	track.addEventListener('scroll', function () {
		if (!settle) {
			settle = requestAnimationFrame(update);
		}
		if (!('onscrollend' in window)) {
			clearTimeout(restTimer);
			restTimer = setTimeout(rest, 150);
		}
	}, { passive: true });
	track.addEventListener('scrollend', rest);

	// Only the current slide takes clicks itself (to play the video); a neighbour's click scrolls to it (mod.css
	// covers it so the click lands here, not in its video)
	track.addEventListener('click', function (event) {
		var slide = event.target.closest('.gallerySlide');
		if (slide && slide !== current) {
			show(slide);
		}
	});

	track.addEventListener('keydown', function (event) {
		var by = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
		if (by) {
			event.preventDefault();
			step(by);
		}
	});

	// A chevron over each neighbour's edge
	if (slides.length > 1) {
		[-1, 1].forEach(function (way) {
			var arrow = document.createElement('button');
			arrow.type = 'button';
			arrow.className = 'galleryArrow shown ' + (way < 0 ? 'galleryPrevious' : 'galleryNext');
			arrow.setAttribute('aria-label', way < 0 ? 'Previous' : 'Next');
			arrow.innerHTML = CHEVRON;
			arrow.addEventListener('click', function () {
				step(way);
			});
			gallery.appendChild(arrow);
		});
	}

	// Hidden in its tab until it's opened (or the window resizes), so lines the current slide up again then
	new ResizeObserver(function () {
		if (track.clientWidth) {
			show(current, false);
		}
	}).observe(track);
	gallery.classList.add('galleryReady');
});
