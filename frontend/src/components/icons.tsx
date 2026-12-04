import type { SVGProps } from 'react'

/** Small stroke icons (24-unit grid, 1.75 stroke) so nav and status marks share one style. */
const paths = {
  ask: 'M4 5h16v11H9l-5 4V5z M8 9h8 M8 12.5h5',
  history: 'M12 7v5l3 2 M3.5 12a8.5 8.5 0 1 0 2.5-6 M3 4v4h4',
  connections: 'M7 3v5 M17 3v5 M5 8h14v3a7 7 0 0 1-14 0V8z M12 18v3',
  schema: 'M4 5h7v5H4z M13 14h7v5h-7z M7.5 10v6.5H13 M11 7.5h5.5V14',
  audit: 'M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6l8-3z M8.5 12l2.5 2.5 4.5-5',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  cross: 'M6 6l12 12 M18 6L6 18',
  dash: 'M6 12h12',
  copy: 'M9 9h10v10H9z M5 15V5h10',
  download: 'M12 4v11 M7 10.5l5 5 5-5 M5 20h14',
  signout: 'M15 4h4v16h-4 M10 8l-4 4 4 4 M6 12h10',
  chevron: 'M9 6l6 6-6 6',
  sidebar: 'M4 5h16v14H4z M9.5 5v14',
  arrowUp: 'M12 19V5 M6 11l6-6 6 6',
  code: 'M8.5 8l-4 4 4 4 M15.5 8l4 4-4 4 M13.5 5l-3 14',
  pulse: 'M3 12h4l2.5-6 5 12 2.5-6H21',
  shield: 'M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6l8-3z',
  stop: 'M7 7h10v10H7z',
  compose: 'M12 5H6a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6 M17.5 3.5l3 3L13 14l-4 1 1-4 7.5-7.5z',
  pencil: 'M15.5 4.5l4 4L9 19H5v-4L15.5 4.5z',
  database: 'M5 6c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3z M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6 M5 12c0 1.7 3.1 3 7 3s7-1.3 7-3',
  plus: 'M12 5v14 M5 12h14',
  trash: 'M5 7h14 M10 7V4h4v3 M7 7l1 13h8l1-13',
  send: 'M5 12h13 M13 6l6 6-6 6',
} as const

export type IconName = keyof typeof paths

export function Icon({ name, className = 'h-4 w-4', ...rest }: { name: IconName } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className={className}
      {...rest}
    >
      <path d={paths[name]} />
    </svg>
  )
}
