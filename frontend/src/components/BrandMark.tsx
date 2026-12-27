import { cn } from "../lib/utils";

const SIZE_CLASSES = {
  sm: "size-8 text-xs",
  md: "size-9 text-sm",
  lg: "size-11 text-base",
} as const;

export function BrandMark({
  size = "md",
  framed = true,
  className,
}: {
  size?: keyof typeof SIZE_CLASSES;
  framed?: boolean;
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "grid shrink-0 place-items-center rounded-lg bg-primary font-extrabold text-primary-foreground",
        SIZE_CLASSES[size],
        framed && "shadow-sm ring-1 ring-inset ring-primary-foreground/15",
        className,
      )}
    >
      A
    </span>
  );
}
