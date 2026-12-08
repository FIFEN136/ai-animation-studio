import { Navigate, Route, Routes } from "react-router-dom"; import { useStore } from "@/lib/store"; import { AppShell } from "@/components/AppShell";
import Login from "@/pages/Login"; import Dashboard from "@/pages/Dashboard"; import Projects from "@/pages/Projects"; import Create from "@/pages/Create"; import Studio from "@/pages/Studio"; import AgentsPage from "@/pages/Agents";
import LibraryPage from "@/pages/Library"; import Montage from "@/pages/Montage"; import Delivery from "@/pages/Delivery"; import SettingsPage from "@/pages/Settings";
export default function App() {
  const token = useStore((s) => s.token);
  if (!token) return <Routes><Route path="*" element={<Login />} /></Routes>;
  return (<Routes><Route element={<AppShell />}>
    <Route index element={<Dashboard />} /><Route path="projects" element={<Projects />} /><Route path="create" element={<Create />} />
    <Route path="studio/:id?" element={<Studio />} /><Route path="agents/:id?" element={<AgentsPage />} /><Route path="library" element={<LibraryPage />} />
    <Route path="montage/:id?" element={<Montage />} /><Route path="delivery/:id?" element={<Delivery />} /><Route path="settings" element={<SettingsPage />} /><Route path="login" element={<Navigate to="/" />} /><Route path="*" element={<Navigate to="/" />} />
  </Route></Routes>);
}
