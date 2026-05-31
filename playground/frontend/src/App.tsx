import { useCallback, useEffect, useState } from "react";
import { getCurrentUser, type User } from "./api";
import Dashboard from "./pages/Dashboard";
import ExperimentView from "./pages/ExperimentView";
import Login from "./pages/Login";
import NewHoldout from "./pages/NewHoldout";
import VerifyLink from "./pages/VerifyLink";

type Route =
  | { name: "login" }
  | { name: "verify" }
  | { name: "dashboard" }
  | { name: "new_holdout" }
  | { name: "experiment"; id: string };

function routeFromUrl(): Route {
  const params = new URLSearchParams(window.location.search);
  if (params.get("token")) return { name: "verify" };
  const path = window.location.pathname;
  if (path.startsWith("/experiments/")) {
    return { name: "experiment", id: path.split("/")[2] };
  }
  if (path === "/new") return { name: "new_holdout" };
  return { name: "dashboard" };
}

function pushRoute(r: Route) {
  let url = "/";
  if (r.name === "new_holdout") url = "/new";
  if (r.name === "experiment") url = `/experiments/${r.id}`;
  window.history.pushState({}, "", url);
}

export default function App() {
  const [user, setUser] = useState<User | null | "loading">("loading");
  const [route, setRoute] = useState<Route>(() => routeFromUrl());

  useEffect(() => {
    const handler = () => setRoute(routeFromUrl());
    window.addEventListener("popstate", handler);
    return () => window.removeEventListener("popstate", handler);
  }, []);

  useEffect(() => {
    getCurrentUser().then(setUser);
  }, []);

  const go = useCallback((r: Route) => {
    pushRoute(r);
    setRoute(r);
  }, []);

  if (user === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="w-10 h-10 rounded-full border-4 border-indigo-200 border-t-indigo-600 animate-spin" />
      </div>
    );
  }

  if (route.name === "verify") {
    return (
      <VerifyLink
        onAuthenticated={() => {
          getCurrentUser().then((u) => {
            setUser(u);
            go({ name: "dashboard" });
          });
        }}
      />
    );
  }

  if (!user) {
    return <Login />;
  }

  if (route.name === "new_holdout") {
    return (
      <NewHoldout
        onBack={() => go({ name: "dashboard" })}
        onCreated={(id) => go({ name: "experiment", id })}
      />
    );
  }

  if (route.name === "experiment") {
    return (
      <ExperimentView
        experimentId={route.id}
        onBack={() => go({ name: "dashboard" })}
        onCreated={(id) => go({ name: "experiment", id })}
      />
    );
  }

  return (
    <Dashboard
      user={user}
      onSignOut={() => {
        setUser(null);
        go({ name: "dashboard" });
      }}
      onNewHoldout={() => go({ name: "new_holdout" })}
      onOpen={(id) => go({ name: "experiment", id })}
    />
  );
}
