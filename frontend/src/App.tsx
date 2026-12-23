import { lazy, Suspense } from "react";
import { Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { Loading, ErrorState } from "./components/shared";
import Layout from "./Layout";
const Auth = lazy(() => import("./pages/Auth"));
const Overview = lazy(() => import("./pages/Overview"));
const Documents = lazy(() => import("./pages/Documents"));
const Chat = lazy(() => import("./pages/Chat"));
const Playground = lazy(() => import("./pages/Playground"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Settings = lazy(() => import("./pages/Settings"));
const Evaluation = lazy(() => import("./pages/Evaluation"));
const Agent = lazy(() => import("./pages/Agent"));
function Protected() {
  const auth = useAuth();
  const location = useLocation();
  if (auth.loading) return <Loading />;
  if (auth.error) return <ErrorState error={auth.error} retry={auth.refresh} />;
  return auth.user ? (
    <Outlet />
  ) : (
    <Navigate to="/login" state={{ from: location.pathname }} replace />
  );
}
export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<Auth />} />
        <Route path="/register" element={<Auth />} />
        <Route element={<Protected />}>
          <Route element={<Layout />}>
            <Route index element={<Overview />} />
            <Route path="documents" element={<Documents />} />
            <Route path="chat" element={<Chat />} />
            <Route path="chat/:id" element={<Chat />} />
            <Route path="conversations" element={<Chat listOnly />} />
            <Route path="agent" element={<Agent />} />
            <Route path="agent/:id" element={<Agent />} />
            <Route path="playground" element={<Playground />} />
            <Route path="analytics" element={<Analytics />} />
            <Route path="evaluation" element={<Evaluation />} />
            <Route path="settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
