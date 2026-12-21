import { useId } from "react";

// Small inline icon set (no icon dependency). Icons are decorative: the buttons
// that use them carry their own accessible names.
type Props = { className?: string };

function Icon({ children, className }: Props & { children: React.ReactNode }) {
  return (
    <svg
      className={"icon " + (className ?? "")}
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export const Plus = (p: Props) => <Icon {...p}><path d="M12 5v14M5 12h14" /></Icon>;
export const Menu = (p: Props) => <Icon {...p}><path d="M4 6h16M4 12h16M4 18h16" /></Icon>;
export const Close = (p: Props) => <Icon {...p}><path d="M6 6l12 12M18 6L6 18" /></Icon>;
export const Key = (p: Props) => <Icon {...p}><circle cx="7.5" cy="15.5" r="4.5" /><path d="M10.7 12.3L21 2M17 6l3 3M14.5 8.5l2 2" /></Icon>;
export const Sun = (p: Props) => <Icon {...p}><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></Icon>;
export const Moon = (p: Props) => <Icon {...p}><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" /></Icon>;
export const Globe = (p: Props) => <Icon {...p}><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" /></Icon>;
export const Send = (p: Props) => <Icon {...p}><path d="M12 19V5M5 12l7-7 7 7" /></Icon>;
export const Stop = (p: Props) => <Icon {...p}><rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" /></Icon>;
export const Trash = (p: Props) => <Icon {...p}><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></Icon>;
export const Copy = (p: Props) => <Icon {...p}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a2 2 0 0 1 2-2h8" /></Icon>;
export const Back = (p: Props) => <Icon className={"flip " + (p.className ?? "")}><path d="M15 18l-6-6 6-6" /></Icon>;
export const External = (p: Props) => <Icon className={"flip " + (p.className ?? "")}><path d="M14 4h6v6M20 4L10 14M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></Icon>;
export const Logout = (p: Props) => <Icon className={"flip " + (p.className ?? "")}><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 17l-5-5 5-5M5 12h11" /></Icon>;
export const Chat = (p: Props) => <Icon {...p}><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" /></Icon>;

export function Logo({ size = 28 }: { size?: number }) {
  // Unique per instance: a shared id breaks when the first copy is inside a hidden element.
  const gradient = "nova-logo-" + useId().replace(/[^A-Za-z0-9_-]/g, "");
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="var(--logo-a)" />
          <stop offset="1" stopColor="var(--logo-b)" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={"url(#" + gradient + ")"} />
      <path d="M16 6.5l2.3 7.2 7.2 2.3-7.2 2.3L16 25.5l-2.3-7.2L6.5 16l7.2-2.3z" fill="#fff" />
    </svg>
  );
}
