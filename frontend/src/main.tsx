import React from "react"; import ReactDOM from "react-dom/client"; import { BrowserRouter } from "react-router-dom"; import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App"; import "./index.css"; import { installErrorReporting } from "./lib/api";
installErrorReporting();
const qc = new QueryClient({ defaultOptions: { queries: { retry: (n: number, e: any) => (e?.status >= 400 && e?.status < 500 ? false : n < 1), refetchOnWindowFocus: false, staleTime: 2000 } } });
class Boundary extends React.Component<{ children: React.ReactNode }, { err?: Error }> {
  state: { err?: Error } = {};
  static getDerivedStateFromError(err: Error) { return { err }; }
  componentDidCatch(err: Error, info: React.ErrorInfo) { console.error("[ui] erreur de rendu", err, info.componentStack); fetch("/api/client-log", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ level: "error", message: "Erreur de rendu : " + err.message, stack: (err.stack || "") + (info.componentStack || ""), url: location.href }) }).catch(() => {}); }
  render() { return this.state.err ? <div className="grid min-h-screen place-items-center p-6 text-center"><div><h1 className="text-xl font-bold">Une erreur d'affichage est survenue</h1><p className="mt-2 text-sm text-muted-foreground">{this.state.err.message}</p><p className="mt-1 text-xs text-muted-foreground">L'erreur a été enregistrée dans le journal du serveur (storage/logs/app.log).</p><button className="mt-4 rounded-md bg-primary px-4 py-2 text-white" onClick={() => location.reload()}>Recharger</button></div></div> : this.props.children; }
}
ReactDOM.createRoot(document.getElementById("root")!).render(<Boundary><QueryClientProvider client={qc}><BrowserRouter><App /></BrowserRouter></QueryClientProvider></Boundary>);
