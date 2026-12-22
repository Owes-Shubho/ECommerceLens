import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, RouterProvider, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Skeleton } from "@/components/ui";
import { AppShell } from "@/layouts/AppShell";
import { useAuth } from "@/store/auth";

const page = (load: () => Promise<{ default: React.ComponentType }>) => {
  const C = lazy(load);
  return (
    <Suspense fallback={<Skeleton className="h-96" label="Loading page" />}>
      <C />
    </Suspense>
  );
};

/** Every app page needs a signed-in user; otherwise go to /login and come back afterwards. */
function RequireAuth({ children }: { children: React.ReactNode }) {
  const user = useAuth((s) => s.user);
  const { pathname, search } = useLocation();
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />;
  return <>{children}</>;
}

const router = createBrowserRouter([
  { path: "/login", element: page(() => import("@/pages/LoginPage")) },
  {
    path: "/",
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      { index: true, element: page(() => import("@/pages/OverviewPage")) },
      { path: "sales", element: page(() => import("@/pages/SalesPage")) },
      { path: "customers", element: page(() => import("@/pages/CustomersPage")) },
      { path: "products", element: page(() => import("@/pages/ProductsPage")) },
      { path: "operations", element: page(() => import("@/pages/OperationsPage")) },
      { path: "forecast", element: page(() => import("@/pages/ForecastPage")) },
      { path: "anomalies", element: page(() => import("@/pages/AnomaliesPage")) },
      { path: "assistant", element: page(() => import("@/pages/AssistantPage")) },
      { path: "observatory", element: page(() => import("@/pages/ObservatoryPage")) },
      { path: "datasets", element: page(() => import("@/pages/DatasetsPage")) },
      { path: "design-system", element: page(() => import("@/pages/DesignSystemRoute")) },
      { path: "*", element: page(() => import("@/pages/NotFoundPage")) },
    ],
  },
]);

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, refetchOnWindowFocus: false } } });

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
