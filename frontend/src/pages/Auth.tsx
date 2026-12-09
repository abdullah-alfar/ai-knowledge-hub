import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Link, Navigate, useLocation } from "react-router-dom";
import {
  BookOpen,
  ArrowRight,
  ShieldCheck,
  Layers3,
  MessageSquareText,
} from "lucide-react";
import { useAuth } from "../auth";
import { post } from "../api";
import { Button, Card } from "../components/ui/primitives";
import { ErrorState } from "../components/shared";
import { useState } from "react";
const schema = z.object({
  name: z.string().optional(),
  email: z.email("Enter a valid email address."),
  password: z.string().min(12, "Use at least 12 characters.").max(128),
  password_confirmation: z.string().optional(),
});
type Values = z.infer<typeof schema>;
export default function Auth() {
  const registerPage = useLocation().pathname === "/register";
  const auth = useAuth();
  const [error, setError] = useState<Error | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Values>({
    resolver: zodResolver(
      registerPage
        ? schema
        : schema.extend({
            password: z.string().min(1, "Enter your password.").max(128),
          }),
    ),
  });
  if (auth.user) return <Navigate to="/" replace />;
  const submit = handleSubmit(async (data) => {
    setError(null);
    if (registerPage && data.password !== data.password_confirmation) {
      setError(new Error("Passwords must match."));
      return;
    }
    try {
      const res = await post<{ token: string }>(
        registerPage ? "/register" : "/login",
        data,
      );
      auth.signin(res.token);
    } catch (e) {
      setError(e as Error);
    }
  });
  return (
    <div className="auth-page">
      <aside className="auth-brand">
        <div className="brand">
          <span className="brand-icon">
            <BookOpen size={23} />
          </span>
          AI Knowledge Hub
        </div>
        <div>
          <span className="eyebrow">YOUR KNOWLEDGE, CONNECTED</span>
          <h1>
            Good answers start
            <br />
            with your documents.
          </h1>
          <p>
            Turn everyday information into grounded answers.
            <br />
            See the sources. Understand the pipeline.
          </p>
          <div className="auth-benefits">
            <span>
              <Layers3 /> One place for your knowledge
            </span>
            <span>
              <MessageSquareText /> Answers with clear citations
            </span>
            <span>
              <ShieldCheck /> Private, local AI infrastructure
            </span>
          </div>
        </div>
        <small>LEARN · EXPLORE · UNDERSTAND</small>
      </aside>
      <main className="auth-form">
        <Card>
          <div className="eyebrow">AI KNOWLEDGE HUB</div>
          <h1>{registerPage ? "Create your workspace" : "Welcome back"}</h1>
          <p className="muted">
            {registerPage
              ? "Start exploring the knowledge in your documents."
              : "Sign in to your personal knowledge workspace."}
          </p>
          <form onSubmit={submit} className="stack">
            {registerPage && (
              <label>
                Full name
                <input
                  autoComplete="name"
                  required
                  maxLength={255}
                  {...register("name")}
                />
              </label>
            )}
            <label>
              Email address
              <input type="email" autoComplete="email" {...register("email")} />
              {errors.email && (
                <small className="error">{errors.email.message}</small>
              )}
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete={
                  registerPage ? "new-password" : "current-password"
                }
                {...register("password")}
              />
              {errors.password && (
                <small className="error">{errors.password.message}</small>
              )}
            </label>
            {registerPage && (
              <label>
                Confirm password
                <input
                  type="password"
                  autoComplete="new-password"
                  required
                  {...register("password_confirmation")}
                />
              </label>
            )}
            {error && <ErrorState error={error} />}
            <Button disabled={isSubmitting}>
              {isSubmitting
                ? "Connecting…"
                : registerPage
                  ? "Create account"
                  : "Sign in"}
              <ArrowRight size={16} />
            </Button>
          </form>
          <p className="muted text-sm">
            {registerPage ? "Already have an account?" : "New to the hub?"}{" "}
            <Link to={registerPage ? "/login" : "/register"}>
              {registerPage ? "Sign in" : "Create an account"}
            </Link>
          </p>
        </Card>
        <small className="muted">
          Your documents. Your sources. Your understanding.
        </small>
      </main>
    </div>
  );
}
