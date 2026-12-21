import { useState } from 'react';
import { Link, NavLink, Outlet, ScrollRestoration, useLocation } from 'react-router';
import { Chip, InkDefs } from '../design/primitives';
import { site } from '../content/site';
import { ModeBanner } from './ModeBanner';
import { useSource } from './source-context';
import { useTheme } from './theme';

function LampIcon() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M3 9.5a5 5 0 0 1 10 0H3Z M8 9.5V14 M5.5 14h5" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function ThemeButton() {
  const { theme, toggle } = useTheme();
  const label = theme === 'dark' ? site.theme.toLight : site.theme.toDark;
  return (
    <button type="button" className="theme-btn" aria-pressed={theme === 'dark'} onClick={toggle} title={label}>
      <LampIcon />
      <span className="theme-btn__label">{label}</span>
      <span className="sr-only">{theme === 'dark' ? '(night reading room is on)' : ''}</span>
    </button>
  );
}

/** Top bar, data-mode banner, the routed view, colophon. */
export function AppShell() {
  const source = useSource();
  const { pathname } = useLocation();
  // The phone menu is open for the path it was opened on, so navigating closes it without an effect.
  const [openAt, setOpenAt] = useState<string | null>(null);
  const open = openAt === pathname;

  return (
    <>
      <InkDefs />
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="bar">
        <div className="wrap">
          <Link className="mark" to="/">
            {site.name}
            <sup aria-hidden="true">1</sup>
          </Link>
          <nav aria-label="Views" id="views-nav" data-open={open}>
            <ul>
              {site.nav.map((n) => (
                <li key={n.to}>
                  <NavLink to={n.to} end={n.to === '/'}>
                    {n.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="bar__tools">
            <Chip tone={source.mode === 'live' ? 'verified' : 'archive'} dot title={source.mode === 'live' ? 'Reading the local API' : 'Reading recorded snapshot files'}>
              {source.mode === 'live' ? 'Live' : 'Snapshot'}
            </Chip>
            <ThemeButton />
            <button type="button" className="fn-btn fn-btn--ghost fn-btn--sm menu-btn" aria-expanded={open} aria-controls="views-nav" onClick={() => setOpenAt(open ? null : pathname)}>
              Menu
            </button>
          </div>
        </div>
      </header>
      <ModeBanner />
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="colophon">
        <div className="wrap">
          <p>
            <b>The living law commentary</b>
            {site.colophon.idea}
          </p>
          <p>
            <b>Type</b>
            {site.colophon.type}
          </p>
          <div>
            <b>Palette</b>paper, ink, seal red, verified green, archive blue-grey
            <div className="swatches" aria-hidden="true">
              <i style={{ background: '#F5F2EA' }} />
              <i style={{ background: '#15171C' }} />
              <i style={{ background: '#A8231B' }} />
              <i style={{ background: '#1E6B47' }} />
              <i style={{ background: '#4A5A6A' }} />
            </div>
          </div>
        </div>
      </footer>
      <ScrollRestoration />
    </>
  );
}
