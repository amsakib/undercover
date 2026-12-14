import { useEffect, useState } from "react";
import { api, type Handler } from "./api";
import { onSessionChange, signOut } from "./auth";
import { rememberSidebar, sidebarIsOpen } from "./copilot/remembered";
import { Sidebar } from "./copilot/Sidebar";
import { HandlerContext } from "./handler";
import { Header } from "./Header";
import { Skeleton } from "./Skeleton";
import { SettingsPage } from "./SettingsPage";
import { SignInPage } from "./SignInPage";
import { ClaimPage } from "./ClaimPage";
import { VersionsPage } from "./VersionsPage";
import { EvaluationPage } from "./EvaluationPage";
import { ImprovementPage } from "./ImprovementPage";
import { PerformancePage } from "./PerformancePage";
import { ClaimsPage } from "./ClaimsPage";

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => {
      setHash(window.location.hash);
    };
    window.addEventListener("hashchange", update);
    return () => {
      window.removeEventListener("hashchange", update);
    };
  }, []);
  return hash;
}

function Page({ hash }: Readonly<{ hash: string }>) {
  const claim = /^#\/claims\/(.+)$/.exec(hash);
  if (claim) return <ClaimPage key={claim[1]} claimId={claim[1]} />;
  const evaluation = /^#\/performance\/(\d+)$/.exec(hash);
  if (evaluation)
    return <EvaluationPage key={evaluation[1]} runId={Number(evaluation[1])} />;
  if (hash === "#/performance") return <PerformancePage />;
  if (hash === "#/agent/improvement") return <ImprovementPage />;
  if (hash === "#/agent/versions") return <VersionsPage />;
  if (hash === "#/settings") return <SettingsPage />;
  return <ClaimsPage />;
}

type Session =
  | { state: "checking" }
  | { state: "signed_out"; notice: string }
  | { state: "signed_in"; handler: Handler };

function useSession(): Session {
  const [session, setSession] = useState<Session>({ state: "checking" });
  useEffect(
    () =>
      onSessionChange((signedIn) => {
        if (!signedIn) {
          setSession({ state: "signed_out", notice: "" });
          return;
        }
        setSession((before) =>
          before.state === "signed_out" ? { state: "checking" } : before,
        );
        api
          .me()
          .then((handler) => {
            setSession({ state: "signed_in", handler });
          })
          .catch(() => {
            setSession({
              state: "signed_out",
              notice:
                "You signed in, but you aren't set up as a claims handler. Ask your team lead to add you.",
            });
            void signOut();
          });
      }),
    [],
  );
  return session;
}

export function App() {
  const hash = useHash();
  const session = useSession();
  const [open, setOpen] = useState(sidebarIsOpen);
  const show = (chosen: boolean) => {
    rememberSidebar(chosen);
    setOpen(chosen);
  };
  if (session.state === "checking")
    return (
      <Skeleton label="Checking who is signed in">
        <div className="topbar" />
      </Skeleton>
    );
  if (session.state === "signed_out")
    return <SignInPage notice={session.notice} />;
  const { handler } = session;
  return (
    <HandlerContext value={handler}>
      <Header
        hash={hash}
        handler={handler}
        copilotOpen={open}
        onCopilot={() => {
          show(!open);
        }}
      />
      <div className={open ? "beside-copilot" : undefined}>
        <main>
          <Page hash={hash} />
        </main>
      </div>
      {open && (
        <Sidebar
          handler={handler}
          onClose={() => {
            show(false);
          }}
        />
      )}
    </HandlerContext>
  );
}
