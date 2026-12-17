import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Field, Note } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

export default function Login({ setup }: { setup: boolean }) {
  const client = useQueryClient();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError("");
    try {
      await api(setup ? "/auth/setup" : "/auth/login", "POST", values);
      await client.resetQueries();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-dvh place-items-center p-5">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-2xl border bg-card p-6">
        <div className="flex items-center gap-3">
          <img src="/icon.svg" alt="" className="size-10" />
          <h1 className="text-xl font-semibold">{setup ? "Create your account" : "Sign in to JobDash"}</h1>
        </div>
        {setup && (
          <Field label="Setup code" hint={<>On the machine running JobDash, run <code className="rounded bg-muted px-1">docker compose logs api</code> and copy the code.</>}>
            <Input name="token" required autoComplete="off" autoFocus />
          </Field>
        )}
        <Field label="Username"><Input name="username" required autoComplete="username" autoCapitalize="none" /></Field>
        <Field label="Password" hint={setup ? "At least 10 characters" : undefined}>
          <Input name="password" type="password" required minLength={setup ? 10 : undefined} autoComplete={setup ? "new-password" : "current-password"} />
        </Field>
        {error && <div role="alert"><Note tone="bad">{error}</Note></div>}
        <Button type="submit" size="lg" className="w-full" disabled={busy}>{setup ? "Create account" : "Sign in"}</Button>
      </form>
    </div>
  );
}
