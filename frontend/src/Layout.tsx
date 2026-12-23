import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  BookOpen,
  Bot,
  LayoutDashboard,
  Files,
  MessageSquareText,
  MessagesSquare,
  FlaskConical,
  ChartNoAxesCombined,
  Gauge,
  Settings,
  PanelLeftClose,
  PanelLeftOpen,
  Moon,
  Sun,
  LogOut,
  ChevronDown,
  ArrowUpRight,
} from "lucide-react";
import * as Dropdown from "@radix-ui/react-dropdown-menu";
import { useAuth } from "./auth";
import { Button } from "./components/ui/primitives";
import { toast } from "sonner";
const links = [
  ["/", "Overview", LayoutDashboard],
  ["/documents", "Documents", Files],
  ["/chat", "AI Chat", MessageSquareText],
  ["/conversations", "Conversations", MessagesSquare],
  ["/agent", "AI Agent", Bot],
  ["/playground", "RAG Playground", FlaskConical],
  ["/analytics", "AI Analytics", ChartNoAxesCombined],
  ["/evaluation", "Evaluation", Gauge],
  ["/settings", "Settings", Settings],
] as const;
export default function Layout() {
  const auth = useAuth();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [dark, setDark] = useState(
    localStorage.getItem("hub.theme") === "dark",
  );
  const current =
    links.find(([p]) =>
      p === "/" ? location.pathname === "/" : location.pathname.startsWith(p),
    )?.[1] || "Workspace";
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("hub.theme", dark ? "dark" : "light");
  }, [dark]);
  return (
    <div className={`app-layout ${collapsed ? "collapsed" : ""}`}>
      <aside className="sidebar">
        <NavLink className="brand" to="/">
          <span className="brand-icon">
            <BookOpen size={22} />
          </span>
          <span className="sidebar-label">
            Knowledge Hub<small>AI WORKSPACE</small>
          </span>
        </NavLink>
        <div className="workspace-label sidebar-label">WORKSPACE</div>
        <nav>
          {links.map(([href, label, Icon]) => (
            <NavLink
              key={href}
              end={href === "/"}
              to={href}
              title={label}
              className={({ isActive }) =>
                `nav-item ${isActive ? "active" : ""}`
              }
            >
              <Icon size={19} />
              <span className="sidebar-label">{label}</span>
              {label === "AI Chat" && (
                <span className="mini-tag sidebar-label">AI</span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom sidebar-label">
          <div className="local-dot" /> Local-first learning
          <p>
            Explore how retrieval becomes
            <br />a grounded answer.
          </p>
          <NavLink to="/playground">
            Open the playground <ArrowUpRight size={14} />
          </NavLink>
        </div>
        <Button
          variant="ghost"
          className="sidebar-toggle"
          aria-label="Toggle sidebar"
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed ? (
            <PanelLeftOpen size={18} />
          ) : (
            <PanelLeftClose size={18} />
          )}
          <span className="sidebar-label">Collapse sidebar</span>
        </Button>
      </aside>
      <div className="workspace">
        <header className="header">
          <div className="breadcrumb">
            Workspace <span>/</span>
            <strong>{current}</strong>
          </div>
          <div className="header-actions">
            <span className="workspace-tag">
              <span className="local-dot" />
              Personal workspace
            </span>
            <Button
              variant="ghost"
              aria-label="Toggle theme"
              onClick={() => setDark(!dark)}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </Button>
            <Dropdown.Root>
              <Dropdown.Trigger className="profile-trigger">
                <span className="avatar">
                  {auth.user?.name.slice(0, 2).toUpperCase()}
                </span>
                <span className="profile-name">{auth.user?.name}</span>
                <ChevronDown size={14} />
              </Dropdown.Trigger>
              <Dropdown.Portal>
                <Dropdown.Content
                  className="profile-menu"
                  align="end"
                  sideOffset={12}
                >
                  <strong>{auth.user?.name}</strong>
                  <small>{auth.user?.email}</small>
                  <Dropdown.Separator />
                  <Dropdown.Item
                    onSelect={() => {
                      void auth.logout().catch((e) => toast.error(e.message));
                    }}
                  >
                    <LogOut size={16} /> Sign out
                  </Dropdown.Item>
                </Dropdown.Content>
              </Dropdown.Portal>
            </Dropdown.Root>
          </div>
        </header>
        <main className="main">
          <Outlet />
        </main>
        <footer>
          AI Knowledge Hub{" "}
          <span>Grounded in your documents · Powered by local AI</span>
        </footer>
      </div>
    </div>
  );
}
