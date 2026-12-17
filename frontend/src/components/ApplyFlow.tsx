import { useMutation, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { type Application, api } from "@/lib/api";

type Pending = { id: number; title: string; company: string; document_id?: number | null };
const KEY = "pending-apply";
const Context = createContext<{ apply: (job: Pending & { url: string }) => void; log: (job: Pending) => void }>({ apply: () => {}, log: () => {} });
export const useApply = () => useContext(Context);

export function useRefresh() {
  const client = useQueryClient();
  return useCallback(() => {
    for (const key of ["jobs", "job", "counts", "applications", "stats", "documents"]) client.invalidateQueries({ queryKey: [key] });
  }, [client]);
}

/** Opens the posting, then asks "Did you apply?" when you come back. Survives the phone closing the app in between. */
export function ApplyProvider({ children }: { children: ReactNode }) {
  const [asking, setAsking] = useState<Pending | null>(null);
  const refresh = useRefresh();

  useEffect(() => {
    const check = () => {
      if (document.visibilityState !== "visible") return;
      const raw = localStorage.getItem(KEY);
      if (raw) setAsking(JSON.parse(raw));
    };
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
    return () => { document.removeEventListener("visibilitychange", check); window.removeEventListener("focus", check); };
  }, []);

  const undo = async (a: Application) => {
    await api(`/applications/${a.id}`, "DELETE");
    refresh();
  };
  const save = useMutation({
    mutationFn: (job: Pending) => api<Application>("/applications", "POST", { job_id: job.id, document_id: job.document_id ?? null }),
    onSuccess: (a) => {
      refresh();
      toast.success(`Logged: ${a.role}`, { description: "Follow-up reminder set for 7 days.", action: { label: "Undo", onClick: () => undo(a) } });
    },
    onError: (e) => toast.error(e.message),
  });
  const done = () => { localStorage.removeItem(KEY); setAsking(null); };

  const apply = useCallback((job: Pending & { url: string }) => {
    localStorage.setItem(KEY, JSON.stringify({ id: job.id, title: job.title, company: job.company, document_id: job.document_id }));
    window.open(job.url, "_blank", "noopener,noreferrer");
  }, []);

  return (
    <Context.Provider value={{ apply, log: save.mutate }}>
      {children}
      <Dialog open={!!asking} onOpenChange={(open) => { if (!open) done(); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Did you apply?</DialogTitle>
            <DialogDescription>{asking?.title}{asking?.company ? ` at ${asking.company}` : ""}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" size="lg" onClick={done}>Not yet</Button>
            <Button size="lg" autoFocus onClick={() => { if (asking) save.mutate(asking); done(); }}>Yes, log it</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Context.Provider>
  );
}
