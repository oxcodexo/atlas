export function LoadingScreen({ label }: { label: string }) {
  return (
    <main
      className="flex min-h-screen items-center justify-center gap-3 bg-background px-6 text-sm font-medium tracking-[-0.01em] text-muted-foreground"
      aria-live="polite"
    >
      <span
        className="size-5 animate-spin rounded-full border-2 border-primary/20 border-t-primary motion-reduce:animate-none"
        aria-hidden="true"
      />
      {label}
    </main>
  );
}
