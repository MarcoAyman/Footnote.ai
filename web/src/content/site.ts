/** Site-wide copy: the mark, navigation and colophon. */
export const site = {
  name: 'Footnote.ai',
  tagline: 'Nothing without a source.',
  nav: [
    { to: '/', label: 'Story' },
    { to: '/app', label: 'Workspace' },
    { to: '/proof', label: 'Proof' },
    { to: '/architecture', label: 'Architecture' },
    { to: '/corpus', label: 'Corpus' },
  ],
  theme: { toLight: 'Daylight', toDark: 'Night reading room' },
  colophon: {
    idea: 'Set like a German law commentary: the text large, margin numbers down the side, every claim with a footnote that opens the real page.',
    type: 'Source Serif 4 for law and answers, IBM Plex Sans for the interface, IBM Plex Mono for the glass box.',
    licence: 'Code under the MIT licence. Statutes and documents keep their own licences.',
  },
} as const;
