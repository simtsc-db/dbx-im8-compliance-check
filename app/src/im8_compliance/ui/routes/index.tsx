import { createFileRoute } from "@tanstack/react-router";
import { Suspense, useState } from "react";
import { QueryErrorResetBoundary, useQueryClient } from "@tanstack/react-query";
import { ErrorBoundary } from "react-error-boundary";
import { Skeleton } from "@/components/ui/skeleton";
import { Dashboard } from "@/components/dashboard/dashboard";
import { ModeToggle } from "@/components/apx/mode-toggle";
import { VersionSelector } from "@/components/dashboard/version-selector";

export const Route = createFileRoute("/")({
  component: () => <Index />,
});

function Index() {
  const [catalogVersion, setCatalogVersion] = useState<string | undefined>(undefined);
  const queryClient = useQueryClient();

  const handleVersionChange = (version: string | undefined) => {
    setCatalogVersion(version);
    queryClient.invalidateQueries({ queryKey: ["/api/assessment/summary"] });
    queryClient.invalidateQueries({ queryKey: ["/api/assessment/controls"] });
  };

  const csvUrl = catalogVersion
    ? `/api/assessment/export/csv?catalog_version=${catalogVersion}`
    : "/api/assessment/export/csv";

  return (
    <div className="min-h-screen bg-background">
      <header className="bg-[#1b2a4a] text-white px-8 py-5 flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">IM8 Compliance Assessment</h1>
          <p className="text-sm opacity-80 mt-1">
            Databricks Platform vs Singapore IM8 Reform Controls
          </p>
        </div>
        <div className="flex items-center gap-3">
          <Suspense fallback={<Skeleton className="h-8 w-[260px]" />}>
            <VersionSelector
              catalogVersion={catalogVersion}
              onChange={handleVersionChange}
            />
          </Suspense>
          <ModeToggle />
          <a
            href={csvUrl}
            className="px-4 py-2 rounded-md border border-white/50 text-sm hover:bg-white/10 transition-colors"
          >
            Download CSV
          </a>
        </div>
      </header>
      <main className="max-w-[1400px] mx-auto p-6">
        <QueryErrorResetBoundary>
          {({ reset }) => (
            <ErrorBoundary
              onReset={reset}
              fallbackRender={({ resetErrorBoundary }) => (
                <div className="text-center py-12">
                  <p className="text-destructive mb-4">
                    Something went wrong loading the assessment.
                  </p>
                  <button
                    onClick={resetErrorBoundary}
                    className="px-4 py-2 bg-primary text-primary-foreground rounded-md"
                  >
                    Try again
                  </button>
                </div>
              )}
            >
              <Suspense
                fallback={
                  <div className="space-y-4">
                    <div className="grid grid-cols-6 gap-4">
                      {Array.from({ length: 6 }).map((_, i) => (
                        <Skeleton key={i} className="h-24 rounded-lg" />
                      ))}
                    </div>
                    <Skeleton className="h-96 rounded-lg" />
                  </div>
                }
              >
                <Dashboard catalogVersion={catalogVersion} />
              </Suspense>
            </ErrorBoundary>
          )}
        </QueryErrorResetBoundary>
      </main>
      <footer className="text-center py-6 text-xs text-muted-foreground space-y-1">
        <p>
          Based on publicly available Databricks documentation. Controls marked
          &apos;Customer Responsibility&apos; require agency implementation.
        </p>
        <p>Evidence gathered by AI agent — verify with official documentation.</p>
      </footer>
    </div>
  );
}
