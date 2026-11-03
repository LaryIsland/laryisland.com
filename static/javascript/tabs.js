// Tabs on mod pages. Without JavaScript the tab bar stays hidden and every panel shows, one after another, under its own heading.
// The open tab goes in the URL (#changelog), so a link can open a page on a particular tab.
document.querySelectorAll('.modTabs').forEach(function (container) {
	var tabs = Array.prototype.slice.call(container.querySelectorAll('[role="tab"]'));

	function select(tab, fromUser) {
		tabs.forEach(function (other) {
			var selected = other === tab;
			other.setAttribute('aria-selected', selected ? 'true' : 'false');
			other.tabIndex = selected ? 0 : -1;
			document.getElementById(other.getAttribute('aria-controls')).hidden = !selected;
		});
		if (fromUser) {
			// replaceState, so switching tabs doesn't jump the page or fill up the back button
			history.replaceState(null, '', '#' + tab.getAttribute('aria-controls'));
		}
	}

	tabs.forEach(function (tab, index) {
		tab.addEventListener('click', function () {
			select(tab, true);
		});
		// Arrow keys, Home and End move between tabs, as screen reader users expect
		tab.addEventListener('keydown', function (event) {
			var next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: tabs.length - 1 }[event.key];
			if (next === undefined) {
				return;
			}
			event.preventDefault();
			var target = tabs[(next + tabs.length) % tabs.length];
			select(target, true);
			target.focus();
		});
	});

	var linked = tabs.filter(function (tab) {
		return '#' + tab.getAttribute('aria-controls') === window.location.hash;
	})[0];
	select(linked || tabs[0], false);
	container.classList.add('tabsReady');
	// Hiding the other panels moves the linked one, so scroll back to it
	if (linked) {
		container.scrollIntoView();
	}
});
