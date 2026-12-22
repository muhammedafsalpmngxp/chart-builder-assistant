import type { ReactNode } from "react";

/** Line icons drawn with currentColor, so they follow the text colour and the theme. */
function Icon({ children, size = 18 }: { children: ReactNode; size?: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export const SidebarIcon = () => (
  <Icon>
    <rect x="3" y="4" width="18" height="16" rx="3" />
    <path d="M9 4v16" />
  </Icon>
);
export const NewChatIcon = () => (
  <Icon>
    <path d="M12 4H7a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3v-5" />
    <path d="M18.4 3.6a1.7 1.7 0 0 1 2.4 2.4L13 13.8 9.8 14.6l.8-3.2z" />
  </Icon>
);
export const TrashIcon = () => (
  <Icon size={16}>
    <path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
  </Icon>
);
export const SunIcon = () => (
  <Icon>
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </Icon>
);
export const MoonIcon = () => (
  <Icon>
    <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
  </Icon>
);
export const ArrowUpIcon = () => (
  <Icon size={20}>
    <path d="M12 19V5M6 11l6-6 6 6" strokeWidth="2.2" />
  </Icon>
);
export const ArrowDownIcon = () => (
  <Icon>
    <path d="M12 5v14M6 13l6 6 6-6" />
  </Icon>
);
export const CopyIcon = () => (
  <Icon size={15}>
    <rect x="9" y="9" width="11" height="11" rx="2.5" />
    <path d="M5 15a2 2 0 0 1-1-1.7V6.5A2.5 2.5 0 0 1 6.500 4h6.800A2 2 0 0 1 15 5" />
  </Icon>
);
export const CheckIcon = () => (
  <Icon size={15}>
    <path d="M20 6 9 17l-5-5" strokeWidth="2.2" />
  </Icon>
);
export const DownloadIcon = () => (
  <Icon size={16}>
    <path d="M12 4v11M7 11l5 5 5-5M5 20h14" />
  </Icon>
);
export const RetryIcon = () => (
  <Icon size={16}>
    <path d="M20 11a8 8 0 1 0-2.300 6.300M20 4v7h-7" />
  </Icon>
);
/** The product mark: a drilling derrick. */
export const LogoIcon = ({ size = 22 }: { size?: number }) => (
  <Icon size={size}>
    <path d="M9.500 3h5M10 3 5 21M14 3l5 18M3 21h18M8.300 9h7.400M6.700 15h10.600M8.300 9l9 6M15.700 9l-9 6" />
  </Icon>
);
