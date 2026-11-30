import { ThemeProvider } from './context/ThemeContext';
import { SessionProvider, useSession } from './context/SessionContext';
import { ToastProvider, useToast } from './context/ToastContext';
import { ApiStatusProvider } from './context/ApiStatusContext';
import { WorkspaceProvider } from './context/WorkspaceContext';
import { Layout, type NavScreen } from './components/Layout';
import { EmptyState } from './components/ui';
import { Login } from './screens/Login';
import { Home } from './screens/Home';
import { NewTest } from './screens/NewTest';
import { LiveRun } from './screens/LiveRun';
import { RequestResults } from './screens/RequestResults';
import { Results } from './screens/Results';
import { History } from './screens/History';
import { Secrets } from './screens/Secrets';
import { Settings } from './screens/Settings';
import { navigate, paths, useRoute } from './lib/router';

function Routes() {
  const { mode, session, signOut } = useSession();
  const toast = useToast();
  const route = useRoute();

  if (mode === null) return <div style={{ minHeight: '100vh' }} aria-busy="true" />; // asking the coordinator which sign-in
  if (!session) {
    return <Login onLogin={() => { navigate(route.name === 'notfound' ? paths.home : window.location.hash.slice(1) || paths.home); toast('Authenticated successfully', '#2FD37A'); }} />;
  }

  let active: NavScreen = 'home';
  let content;
  switch (route.name) {
    case 'home':
      content = <Home />;
      break;
    case 'new':
      active = 'new';
      // One instance across #/new → #/new/<id>, so the form survives submitting; it resets itself on a fresh #/new.
      content = <NewTest key="new" campaignId={route.id} initialTarget={route.query.get('target')} />;
      break;
    case 'live':
      active = 'campaign';
      content = <LiveRun key={route.id} campaignId={route.id!} />;
      break;
    case 'group':
      active = 'campaign';
      content = <RequestResults key={route.id} campaignId={route.id!} />;
      break;
    case 'results':
      active = 'campaign';
      content = <Results key={route.id} campaignId={route.id!} />;
      break;
    case 'history':
      active = 'history';
      content = <History />;
      break;
    case 'secrets':
      active = 'secrets';
      content = <Secrets />;
      break;
    case 'settings':
      active = 'settings';
      content = <Settings />;
      break;
    default:
      content = <EmptyState title="Page not found" action={<button className="btn-ghost" onClick={() => navigate(paths.home)}>Services</button>} />;
  }

  return (
    <Layout
      active={active}
      onLogout={async () => {
        await signOut();
        toast('Signed out', '#B9B2A3');
      }}
    >
      {content}
    </Layout>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <SessionProvider>
        <ToastProvider>
          <ApiStatusProvider>
            <WorkspaceProvider>
              <Routes />
            </WorkspaceProvider>
          </ApiStatusProvider>
        </ToastProvider>
      </SessionProvider>
    </ThemeProvider>
  );
}
