import { useCallback, useEffect, useState } from "react";
import type { DemoPreset } from "./types/vedette";
import { LandingPage } from "./pages/LandingPage";
import { WorkbenchPage } from "./pages/WorkbenchPage";

type Route = "/" | "/scout";

function readRoute(): Route {
  const path = window.location.pathname;
  if (path.startsWith("/scout")) return "/scout";
  if (new URLSearchParams(window.location.search).has("run")) return "/scout";
  return "/";
}

export function App() {
  const [route, setRoute] = useState<Route>(() => readRoute());
  const [pendingPreset, setPendingPreset] = useState<DemoPreset | null>(null);

  useEffect(() => {
    const onPopState = () => setRoute(readRoute());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = useCallback((next: Route, preset: DemoPreset | null = null) => {
    setPendingPreset(preset);
    if (window.location.pathname !== next) {
      window.history.pushState({}, "", next);
    }
    setRoute(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const handleRunPreset = useCallback(
    (preset: DemoPreset) => {
      navigate("/scout", preset);
    },
    [navigate],
  );

  if (route === "/scout") {
    return (
      <WorkbenchPage
        initialPreset={pendingPreset}
        onGoHome={() => navigate("/")}
      />
    );
  }

  return (
    <LandingPage
      onOpenWorkbench={() => navigate("/scout")}
      onRunPreset={handleRunPreset}
    />
  );
}

export default App;
