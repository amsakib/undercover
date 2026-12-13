import { useEffect, useState } from "react";
import { api, type Handler } from "./api";
import { onSessionChange, signOut } from "./auth";
import { rememberSidebar, sidebarIsOpen } from "./copilot/remembered";
import { CollapsedTab, Sidebar } from "./copilot/Sidebar";
import { HandlerContext } from "./handler";
import { SettingsPage } from "./SettingsPage";
import { SignInPage } from "./SignInPage";
import { ClaimPage } from "./ClaimPage";
import { ConfigurationPage } from "./ConfigurationPage";
import { EvaluationPage } from "./EvaluationPage";
import { ImprovementPage } from "./ImprovementPage";
import { ScoreboardPage } from "./ScoreboardPage";
import { QueuePage } from "./QueuePage";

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
  const evaluation = /^#\/scoreboard\/(\d+)$/.exec(hash);
  if (evaluation)
    return <EvaluationPage key={evaluation[1]} runId={Number(evaluation[1])} />;
  if (hash === "#/scoreboard") return <ScoreboardPage />;
  if (hash === "#/improvement") return <ImprovementPage />;
  if (hash === "#/configuration") return <ConfigurationPage />;
  if (hash === "#/settings") return <SettingsPage />;
  return <QueuePage />;
}

const PAGES: [string, string][] = [
  ["#/", "Queue"],
  ["#/scoreboard", "Scoreboard"],
  ["#/improvement", "Improvement"],
  ["#/configuration", "Configuration"],
  ["#/settings", "Settings"],
];

function section(hash: string): string {
  const found = PAGES.find(
    ([href]) => href !== "#/" && (hash === href || hash.startsWith(`${href}/`)),
  );
  return found ? found[0] : "#/";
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

function TopBar({
  hash,
  handler,
  named,
}: Readonly<{ hash: string; handler: Handler; named: boolean }>) {
  return (
    <header className="topbar">
      <a className="brand" href="#/">
        UnderCover <span className="tagline">Claims</span>
      </a>
      <nav>
        {PAGES.map(([href, name]) => (
          <a
            key={href}
            href={href}
            aria-current={section(hash) === href ? "page" : undefined}
          >
            {name}
          </a>
        ))}
      </nav>
      <div className="signed-in">
        {named && (
          <span>
            {handler.name} <span className="muted">{handler.role}</span>
          </span>
        )}
        <button
          type="button"
          className="secondary"
          onClick={() => {
            void signOut();
          }}
        >
          Sign out
        </button>
      </div>
    </header>
  );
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
    return <p className="panel signin">Checking who is signed in.</p>;
  if (session.state === "signed_out")
    return <SignInPage notice={session.notice} />;
  const { handler } = session;
  return (
    <HandlerContext value={handler}>
      <div className={open ? "beside-copilot" : undefined}>
        <TopBar hash={hash} handler={handler} named={!open} />
        <main>
          <Page hash={hash} />
        </main>
      </div>
      {open ? (
        <Sidebar
          handler={handler}
          onCollapse={() => {
            show(false);
          }}
        />
      ) : (
        <CollapsedTab
          onOpen={() => {
            show(true);
          }}
        />
      )}
    </HandlerContext>
  );
}
