import { BrandMark } from "./BrandMark";

export function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="grid min-h-screen place-items-center bg-background px-6 text-foreground">
      <div
        role="status"
        aria-live="polite"
        className="flex flex-col items-center gap-4 text-center"
      >
        <BrandMark size="lg" />
        <div className="flex items-center gap-3 text-sm font-semibold tracking-[-0.01em] text-muted-foreground">
          <span
            className="size-5 animate-spin rounded-full border-2 border-primary/20 border-t-primary motion-reduce:animate-none"
            aria-hidden="true"
          />
          <span>{label}</span>
        </div>
      </div>
    </main>
  );
}
