// Inline SVG icon set (Lucide-style geometry, 24x24 stroke grid).
// Hand-rolled to keep the console dependency-free; every icon takes
// a `size` and forwards the usual SVG props (className, aria, onClick...).
"use client";

import type { ReactNode, SVGProps } from "react";

export type IconProps = SVGProps<SVGSVGElement> & { size?: number };

function I({ children, size = 16, ...rest }: IconProps & { children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {children}
    </svg>
  );
}

/* ---------------- navigation ---------------- */

export const IconGrid = (p: IconProps) => (
  <I {...p}>
    <rect x="3" y="3" width="7" height="7" rx="1.5" />
    <rect x="14" y="3" width="7" height="7" rx="1.5" />
    <rect x="3" y="14" width="7" height="7" rx="1.5" />
    <rect x="14" y="14" width="7" height="7" rx="1.5" />
  </I>
);

export const IconBoxes = (p: IconProps) => (
  <I {...p}>
    <path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z" />
    <path d="m4 7.5 8 4.5 8-4.5" />
    <path d="M12 12v9" />
  </I>
);

export const IconPlay = (p: IconProps) => (
  <I {...p}>
    <path d="m7 4.5 12 7.5-12 7.5v-15Z" />
  </I>
);

export const IconPulse = (p: IconProps) => (
  <I {...p}>
    <path d="M3 12h4l2.5-6 4 12 2.5-6h5" />
  </I>
);

export const IconReport = (p: IconProps) => (
  <I {...p}>
    <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" />
    <path d="M14 3v5h5" />
    <path d="M9 13h6M9 17h4" />
  </I>
);

export const IconRadar = (p: IconProps) => (
  <I {...p}>
    <path d="M19.07 4.93A10 10 0 1 1 4.93 4.93" />
    <path d="M15.54 8.46a5 5 0 1 0-7.08 7.08" />
    <circle cx="12" cy="12" r="1.6" />
  </I>
);

export const IconSettings = (p: IconProps) => (
  <I {...p}>
    <path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z" />
    <path d="M18.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.56V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.56 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.56-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.09a1.7 1.7 0 0 0 1-1.56V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.09a1.7 1.7 0 0 0 1.56 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1Z" />
  </I>
);

/* ---------------- actions ---------------- */

export const IconSearch = (p: IconProps) => (
  <I {...p}>
    <circle cx="11" cy="11" r="7" />
    <path d="m21 21-4.3-4.3" />
  </I>
);

export const IconX = (p: IconProps) => (
  <I {...p}>
    <path d="M18 6 6 18M6 6l12 12" />
  </I>
);

export const IconPlus = (p: IconProps) => (
  <I {...p}>
    <path d="M12 5v14M5 12h14" />
  </I>
);

export const IconCheck = (p: IconProps) => (
  <I {...p}>
    <path d="m4.5 12.5 5 5 10-11" />
  </I>
);

export const IconCopy = (p: IconProps) => (
  <I {...p}>
    <rect x="9" y="9" width="12" height="12" rx="2" />
    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
  </I>
);

export const IconRefresh = (p: IconProps) => (
  <I {...p}>
    <path d="M3 12a9 9 0 0 1 15.5-6.2L21 8" />
    <path d="M21 3v5h-5" />
    <path d="M21 12a9 9 0 0 1-15.5 6.2L3 16" />
    <path d="M3 21v-5h5" />
  </I>
);

export const IconExternal = (p: IconProps) => (
  <I {...p}>
    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
    <path d="M15 3h6v6" />
    <path d="M10 14 21 3" />
  </I>
);

export const IconLogout = (p: IconProps) => (
  <I {...p}>
    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
    <path d="m16 17 5-5-5-5" />
    <path d="M21 12H9" />
  </I>
);

export const IconTrash = (p: IconProps) => (
  <I {...p}>
    <path d="M3 6h18" />
    <path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
    <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
    <path d="M10 11v6M14 11v6" />
  </I>
);

export const IconChevronDown = (p: IconProps) => (
  <I {...p}>
    <path d="m6 9 6 6 6-6" />
  </I>
);

export const IconChevronRight = (p: IconProps) => (
  <I {...p}>
    <path d="m9 6 6 6-6 6" />
  </I>
);

export const IconArrowRight = (p: IconProps) => (
  <I {...p}>
    <path d="M5 12h14" />
    <path d="m13 5 7 7-7 7" />
  </I>
);

export const IconPanel = (p: IconProps) => (
  <I {...p}>
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <path d="M9 4v16" />
  </I>
);

export const IconMenu = (p: IconProps) => (
  <I {...p}>
    <path d="M4 6h16M4 12h16M4 18h16" />
  </I>
);

/* ---------------- state ---------------- */

export const IconAlert = (p: IconProps) => (
  <I {...p}>
    <path d="M10.3 3.9 1.9 18a2 2 0 0 0 1.7 3h16.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z" />
    <path d="M12 9v4M12 17h.01" />
  </I>
);

export const IconCheckCircle = (p: IconProps) => (
  <I {...p}>
    <circle cx="12" cy="12" r="9" />
    <path d="m8.5 12.5 2.5 2.5 5-6" />
  </I>
);

export const IconXCircle = (p: IconProps) => (
  <I {...p}>
    <circle cx="12" cy="12" r="9" />
    <path d="m9 9 6 6M15 9l-6 6" />
  </I>
);

export const IconClock = (p: IconProps) => (
  <I {...p}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </I>
);

export const IconKey = (p: IconProps) => (
  <I {...p}>
    <circle cx="7.5" cy="16.5" r="4.5" />
    <path d="m10.7 13.3 8-8" />
    <path d="m16.5 7.5 3 3" />
    <path d="m13.5 10.5 3 3" />
  </I>
);

export const IconZap = (p: IconProps) => (
  <I {...p}>
    <path d="M13 2 3 14h8l-1 8 11-13h-8l0-7Z" />
  </I>
);

export const IconShield = (p: IconProps) => (
  <I {...p}>
    <path d="M12 2 4 5.5v6c0 5 3.4 8.6 8 10.5 4.6-1.9 8-5.5 8-10.5v-6L12 2Z" />
    <path d="m9 12 2 2 4-4.5" />
  </I>
);

export const IconUser = (p: IconProps) => (
  <I {...p}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21c.6-4 4-6 8-6s7.4 2 8 6" />
  </I>
);

export const IconDatabase = (p: IconProps) => (
  <I {...p}>
    <ellipse cx="12" cy="5.5" rx="8" ry="3" />
    <path d="M4 5.5V12c0 1.7 3.6 3 8 3s8-1.3 8-3V5.5" />
    <path d="M4 12v6.5c0 1.7 3.6 3 8 3s8-1.3 8-3V12" />
  </I>
);

export const IconEye = (p: IconProps) => (
  <I {...p}>
    <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
    <circle cx="12" cy="12" r="3" />
  </I>
);

/* ---------------- brand ---------------- */

/** DriftWatch mark: radar sweep inside a rounded square. */
export function LogoMark({ size = 32, className = "" }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect width="32" height="32" rx="8" fill="#4f46e5" />
      <path
        d="M16 6.5 8 10.9v10.2l8 4.4 8-4.4V10.9L16 6.5Z"
        stroke="#fff"
        strokeWidth="1.6"
        strokeLinejoin="round"
        opacity="0.35"
      />
      <path d="M8 10.9 16 15.3l8-4.4" stroke="#fff" strokeWidth="1.6" strokeLinejoin="round" opacity="0.55" />
      <path d="M16 15.3V25.5" stroke="#fff" strokeWidth="1.6" opacity="0.35" />
      <path
        d="m19.8 12.2-5.5 5.5"
        stroke="#fff"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <circle cx="14.8" cy="17.2" r="1.8" fill="#fff" />
      <circle cx="22" cy="10" r="1.4" fill="#a5b4fc" />
    </svg>
  );
}
