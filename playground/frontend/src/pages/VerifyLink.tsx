import { useEffect, useState } from "react";
import { verifyMagicLink } from "../api";

interface Props {
  onAuthenticated: () => void;
}

export default function VerifyLink({ onAuthenticated }: Props) {
  const [status, setStatus] = useState<"verifying" | "error">("verifying");
  const [error, setError] = useState<string>("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");
    if (!token) {
      setError("Missing token in the sign-in link.");
      setStatus("error");
      return;
    }
    verifyMagicLink(token)
      .then(() => {
        // Strip the token from the URL so it can't be re-shared
        window.history.replaceState({}, "", "/");
        onAuthenticated();
      })
      .catch((err) => {
        setError((err as Error).message);
        setStatus("error");
      });
  }, [onAuthenticated]);

  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-4">
      {status === "verifying" ? (
        <>
          <div className="w-10 h-10 rounded-full border-4 border-indigo-200 border-t-indigo-600 animate-spin" />
          <p className="font-semibold text-slate-700">Signing you in…</p>
        </>
      ) : (
        <>
          <div className="text-5xl">😕</div>
          <p className="font-semibold text-slate-700">{error}</p>
          <a href="/" className="text-sm text-indigo-600 hover:text-indigo-700">
            Back to sign in
          </a>
        </>
      )}
    </div>
  );
}
