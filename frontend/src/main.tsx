import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./style.css";

if (import.meta.env.DEV && "serviceWorker" in navigator) {
  void navigator.serviceWorker.getRegistrations()
    .then(async (registrations) => {
      if (!registrations.length) return;
      const results = await Promise.all(registrations.map((registration) => registration.unregister()));
      if (!results.some(Boolean)) return;
      await Promise.all((await caches.keys()).map((key) => caches.delete(key)));
      window.location.reload();
    })
    .catch((error: unknown) => {
      console.error("Could not remove a stale development service worker.", error);
    });
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
