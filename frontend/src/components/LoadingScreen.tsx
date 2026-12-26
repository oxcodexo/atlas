export function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="grid min-h-screen place-items-center bg-background px-6 text-foreground">
      <div
        role="status"
        aria-live="polite"
        className="flex flex-col items-center gap-4 text-center"
      >
        <span
          className="grid size-11 place-items-center rounded-lg bg-primary text-base font-extrabold text-primary-foreground shadow-sm ring-1 ring-inset ring-white/15"
          aria-hidden="true"
        >
          A
        </span>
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
