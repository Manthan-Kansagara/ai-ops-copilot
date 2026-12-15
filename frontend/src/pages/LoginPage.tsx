import { ArrowRight, Eye, EyeOff, Lock } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import { AuthShowcaseLayout } from "@/components/AuthShowcaseLayout";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/hooks/useAuth";

interface DemoAccount {
  label: string;
  email: string;
  password: string;
}

function getDemoAccounts(): DemoAccount[] {
  if (import.meta.env.VITE_SHOW_DEMO_HELP !== "true") {
    return [];
  }
  const candidates: DemoAccount[] = [
    {
      label: "Admin",
      email:
        (import.meta.env.VITE_DEMO_ADMIN_EMAIL as string | undefined) ?? "",
      password:
        (import.meta.env.VITE_DEMO_ADMIN_PASSWORD as string | undefined) ?? "",
    },
    {
      label: "Reviewer",
      email:
        (import.meta.env.VITE_DEMO_REVIEWER_EMAIL as string | undefined) ?? "",
      password:
        (import.meta.env.VITE_DEMO_REVIEWER_PASSWORD as string | undefined) ??
        "",
    },
    {
      label: "User",
      email: (import.meta.env.VITE_DEMO_USER_EMAIL as string | undefined) ?? "",
      password:
        (import.meta.env.VITE_DEMO_USER_PASSWORD as string | undefined) ?? "",
    },
  ];
  return candidates.filter((item) => item.email && item.password);
}

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const justRegistered = searchParams.get("registered") === "1";
  const demoAccounts = getDemoAccounts();

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);

    const trimmedEmail = email.trim().toLowerCase();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setErrorMessage("Enter a valid email address.");
      return;
    }
    if (!password) {
      setErrorMessage("Enter your password.");
      return;
    }

    setIsSubmitting(true);
    try {
      await login({ email: trimmedEmail, password });
      navigate("/home", { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Sign in failed. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <AuthShowcaseLayout>
      <Card className="w-full border-border/80 bg-card/85 shadow-xl shadow-indigo-500/5 backdrop-blur-xl dark:shadow-black/40">
        <CardHeader className="space-y-1.5">
          <div className="flex items-center justify-between">
            <CardTitle className="text-xl font-semibold">
              Welcome back
            </CardTitle>
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-accent text-accent-foreground">
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </div>
          <CardDescription>
            Sign in to manage tickets, smart knowledge search, and human
            approvals.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {justRegistered && (
            <div
              role="status"
              className="rounded-lg border border-border bg-accent/80 px-3 py-2 text-sm text-accent-foreground"
            >
              Account created. Sign in with your email and password.
            </div>
          )}

          {errorMessage && (
            <div
              role="alert"
              className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive"
            >
              {errorMessage}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div className="space-y-1.5">
              <Label htmlFor="login-email">Email</Label>
              <Input
                id="login-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="bg-background/70"
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="login-password">Password</Label>
              <div className="relative">
                <Input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="bg-background/70 pr-10"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute inset-y-0 right-0 flex items-center px-3 text-muted-foreground transition-colors hover:text-foreground"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <Button
              type="submit"
              className="w-full gap-2 bg-gradient-to-r from-indigo-600 to-primary text-white shadow-md shadow-indigo-500/20 transition-all hover:brightness-110 dark:from-indigo-500 dark:to-cyan-500"
              disabled={isSubmitting}
            >
              <span>{isSubmitting ? "Signing in..." : "Sign in"}</span>
              {!isSubmitting && (
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              )}
            </Button>
          </form>

          {demoAccounts.length > 0 && (
            <div className="space-y-2 border-t border-border/80 pt-3">
              <p className="text-xs font-medium text-muted-foreground">
                Quick-fill demo role
              </p>
              <div className="flex flex-wrap gap-2">
                {demoAccounts.map((account) => (
                  <Button
                    key={account.label}
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setEmail(account.email);
                      setPassword(account.password);
                      setErrorMessage(null);
                    }}
                  >
                    {account.label}
                  </Button>
                ))}
              </div>
            </div>
          )}
        </CardContent>
        <CardFooter className="justify-center border-t border-border/80 pt-4">
          <p className="text-sm text-muted-foreground">
            New user?{" "}
            <Link
              to="/register"
              className="font-medium text-primary hover:underline"
            >
              Create an account
            </Link>
          </p>
        </CardFooter>
      </Card>
    </AuthShowcaseLayout>
  );
}
