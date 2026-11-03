var navBar = document.querySelector('.navBar');

// Page scrollbar: the browser's own can't be kept below the nav bar, so it's hidden (layout.css) and this one is
// drawn in a strip from the bar's bottom edge down. The thumb moves along a track that starts under the stuck bar,
// as a normal scrollbar would; while the banner is on screen the strip starts lower, so the thumb slides out from under the bar.
var root = document.documentElement;
var scrollbar = document.createElement('div');
var thumb = document.createElement('div');
scrollbar.className = 'pageScrollbar';
scrollbar.setAttribute('aria-hidden', 'true');
thumb.className = 'pageScrollbarThumb';
scrollbar.appendChild(thumb);
document.body.appendChild(scrollbar);
root.classList.add('customScrollbar');

var scrollRange = 0; // how far the page scrolls
var thumbTravel = 0; // how far the thumb moves over that range
var scrollbarFrame = 0;

function updateScrollbar() {
	scrollbarFrame = 0;
	var viewport = root.clientHeight;
	scrollRange = root.scrollHeight - viewport;
	scrollbar.hidden = scrollRange <= 0;
	if (scrollbar.hidden) {
		return;
	}
	var nav = navBar.getBoundingClientRect();
	var track = viewport - nav.height;
	var thumbHeight = Math.max(32, track * viewport / root.scrollHeight);
	var progress = Math.min(1, Math.max(0, window.scrollY / scrollRange)); // clamped for overscroll bounce
	thumbTravel = track - thumbHeight;
	scrollbar.style.top = nav.bottom + 'px';
	thumb.style.height = thumbHeight + 'px';
	// The thumb's place on the track, measured from the strip's top rather than the window's
	thumb.style.transform = 'translateY(' + (nav.height + progress * thumbTravel - nav.bottom) + 'px)';
}

function queueScrollbarUpdate() {
	if (!scrollbarFrame) {
		scrollbarFrame = requestAnimationFrame(updateScrollbar);
	}
}

// Dragging the thumb. 'instant' because the page otherwise scrolls smoothly (base.css), which would lag behind the pointer.
var dragStartY = 0;
var dragStartScroll = 0;

thumb.addEventListener('pointerdown', function (event) {
	if (event.button !== 0) {
		return;
	}
	event.preventDefault(); // no text selection while dragging
	thumb.setPointerCapture(event.pointerId);
	thumb.classList.add('dragging');
	dragStartY = event.clientY;
	dragStartScroll = window.scrollY;
});

thumb.addEventListener('pointermove', function (event) {
	if (thumb.hasPointerCapture(event.pointerId) && thumbTravel > 0) {
		window.scrollTo({ top: dragStartScroll + (event.clientY - dragStartY) * scrollRange / thumbTravel, behavior: 'instant' });
	}
});

thumb.addEventListener('lostpointercapture', function () {
	thumb.classList.remove('dragging');
});

// Clicking the strip above or below the thumb pages up or down, like a normal scrollbar
scrollbar.addEventListener('pointerdown', function (event) {
	if (event.target === scrollbar) {
		var direction = event.clientY < thumb.getBoundingClientRect().top ? -1 : 1;
		window.scrollBy({ top: direction * root.clientHeight * 0.9 });
	}
});

// The page's height changes as images load and tabs switch, and the bar's when the web font loads or the links wrap
window.addEventListener('scroll', queueScrollbarUpdate, { passive: true });
window.addEventListener('resize', queueScrollbarUpdate);
new ResizeObserver(queueScrollbarUpdate).observe(document.body);
new ResizeObserver(queueScrollbarUpdate).observe(navBar);
updateScrollbar();

// Show the small wordmark in the nav bar once the banner has scrolled out of view (on pages without one it shows
// from the start: build.py). The window's top pixel doesn't count: scrolled exactly to the bar, the banner's bottom
// edge is touching the window's top, which counts as on screen, or it's left showing by a fraction of a pixel as its
// height is rounded
var banner = document.querySelector('.banner');
if (banner) {
	new IntersectionObserver(function (entries) {
		navBar.classList.toggle('scrolled', !entries[0].isIntersecting);
	}, { rootMargin: '-1px 0px 0px 0px' }).observe(banner);
}
