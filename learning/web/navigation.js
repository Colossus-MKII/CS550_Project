(() => {
  'use strict';
  const nav = document.getElementById('course-nav');
  const sidebar = document.getElementById('sidebar');
  const project = document.getElementById('project-navigation');
  if (!nav || !sidebar || !project) return;
  const groups = [...nav.querySelectorAll('.course-group')];
  const locate = document.getElementById('locate-current-section');
  let previous = null;
  let frame = 0;
  let forceNext = false;
  const page = location.pathname.split('/').at(-1).replace(/(?:\.en)?\.html$/, '');
  const sectionRoutes = [...project.querySelectorAll('a[data-route-section]')]
    .filter(link => link.dataset.routePage === page);

  function reveal(link) {
    if (!sidebar.getClientRects().length) return;
    const bounds = sidebar.getBoundingClientRect();
    const item = link.getBoundingClientRect();
    if (item.top < bounds.top + 12 || item.bottom > bounds.bottom - 12) {
      // Scroll only the outline, leaving the reader's position in the content intact.
      sidebar.scrollTo({
        top: sidebar.scrollTop + item.top - bounds.top - bounds.height * 0.4,
        behavior: 'instant'
      });
    }
  }

  function sync(force) {
    const active = nav.querySelector('a[aria-current="location"]');
    if (!active) return;
    if (sectionRoutes.length) {
      const selected = sectionRoutes.find(link => link.hash === active.hash)
        || sectionRoutes[0];
      sectionRoutes.forEach(link => {
        if (link === selected) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
      });
    }
    const group = active.closest('.course-group');
    groups.forEach(item => item.classList.toggle('is-current', item === group));
    if (active === previous && !force) return;
    previous = active;
    if (group) {
      groups.forEach(item => { item.open = item === group; });
    }
    reveal(active);
  }

  function schedule(force = false) {
    forceNext = forceNext || force;
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const requested = forceNext;
      forceNext = false;
      sync(requested);
    });
  }

  // Reuse each page's existing scroll-based active-section state.
  // Expand the new group in the same update as its active link. Deferring this
  // to another animation frame can leave the highlight inside a closed group,
  // especially while a language switch is restoring the reading position.
  new MutationObserver(() => sync(false)).observe(nav, {
    subtree: true, attributes: true, attributeFilter: ['aria-current']
  });
  new MutationObserver(() => {
    if (sidebar.classList.contains('is-open')) schedule(true);
  }).observe(sidebar, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('hashchange', () => schedule(true));
  window.addEventListener('resize', () => schedule(true));
  window.addEventListener('load', () => schedule(true), { once: true });
  project.addEventListener('click', event => {
    const link = event.target.closest('a');
    if (link && link.pathname === location.pathname && link.search === location.search &&
        !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      sidebar.classList.remove('is-open');
      document.getElementById('menu-toggle')?.setAttribute('aria-expanded', 'false');
    }
  });
  if (locate) {
    locate.hidden = false;
    locate.addEventListener('click', () => schedule(true));
  }
  schedule(true);
})();
