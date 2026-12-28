import './components.css';

/** Line icons on a 24 x 24 grid. Decorative: the text next to an icon carries the meaning. */
const PATHS = {
  shield: 'M12 3l7 3v5c0 4.6-2.9 8.2-7 10-4.1-1.8-7-5.4-7-10V6l7-3zM8.8 12l2.2 2.2 4.2-4.4',
  calendar:
    'M5 5h14a1 1 0 011 1v13a1 1 0 01-1 1H5a1 1 0 01-1-1V6a1 1 0 011-1zM4 10h16M8 3v4M16 3v4M9 15l2 2 4-4',
  letter: 'M4 6h16a1 1 0 011 1v10a1 1 0 01-1 1H4a1 1 0 01-1-1V7a1 1 0 011-1zM3.5 7.5L12 13l8.5-5.5',
  file: 'M7 3h7l5 5v12a1 1 0 01-1 1H7a1 1 0 01-1-1V4a1 1 0 011-1zM14 3v5h5M9 13h6M9 17h4',
  upload: 'M12 16V5M7.5 9L12 4.5 16.5 9M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3',
  send: 'M12 19V6M6.5 11L12 5.5l5.5 5.5',
  chat: 'M5 4h14a2 2 0 012 2v9a2 2 0 01-2 2h-7l-5 4v-4H5a2 2 0 01-2-2V6a2 2 0 012-2zM8 9h8M8 12.5h5',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  cross: 'M6.5 6.5l11 11M17.5 6.5l-11 11',
  alert: 'M12 4l9 16H3l9-16zM12 10v4.5M12 17.5v.01',
  question: 'M9 9a3 3 0 116 0c0 2-3 2.3-3 4.5M12 17.5v.01',
  info: 'M12 11v5.5M12 7.5v.01',
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} />
    </svg>
  );
}
