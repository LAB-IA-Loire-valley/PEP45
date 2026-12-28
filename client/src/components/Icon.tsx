import type { ComponentPropsWithRef } from "react";
const paths = {
  convert: "M3 7h17l-4-4m4 4-4 4M21 17H4l4 4m-4-4 4-4",
  type: "M4 7V4h16v3M12 4v16M8 20h8",
  spacing: "M8 5h13M8 12h13M8 19h13M3 4v16m-2-2 2 2 2-2M1 6l2-2 2 2",
  table: "M3 4h18v16H3ZM3 10h18M3 15h18M10 4v16",
  chevron: "m6 9 6 6 6-6",
  settings: "M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4",
  external: "M13 4h7v7m0-7-9 9m-2-7H4v14h14v-5",
  home: "m3 10 9-7 9 7M5 9v12h5v-7h4v7h5V9",
  profiles:
    "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M16 3a4 4 0 0 1 0 8M22 21v-2a4 4 0 0 0-3-3.87M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  document:
    "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 13h8M8 17h5",
  history: "M3 11a9 9 0 1 1 2.6 7M3 4v7h7M12 7v5l3 2",
  plus: "M12 5v14M5 12h14",
  edit: "m16 3 5 5-12 12-6 1 1-6ZM13 6l5 5",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
  search: "M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  download: "M12 3v12m-5-5 5 5 5-5M5 16v5h14v-5",
  upload: "M12 15V3m-5 5 5-5 5 5M5 16v5h14v-5",
  check: "m5 12 4 4L19 6",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  save: "M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h12l4 4v12a2 2 0 0 1-2 2M7 3v6h10V3M7 21v-8h10v8",
  close: "m6 6 12 12M6 18 18 6",
  keyboard: "M4 5h16v14H4ZM7 9h1m3 0h1m3 0h1M7 13h1m3 0h1m3 0h1M8 16h8",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  refresh: "M20 7a9 9 0 1 0 1 9M20 2v6h-6",
};
export type IconName = keyof typeof paths;
export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function IconButton({
  icon,
  label,
  ...props
}: ComponentPropsWithRef<"button"> & {
  icon: IconName;
  label: string;
}) {
  return (
    <button
      {...props}
      type="button"
      className={"icon-button " + (props.className ?? "")}
      aria-label={label}
      title={label}
    >
      <Icon name={icon} />
    </button>
  );
}
