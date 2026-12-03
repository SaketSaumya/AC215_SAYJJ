import { ThemeProvider } from './context/ThemeContext';
import { SessionProvider, useSession } from './context/SessionContext';
import { ToastProvider, useToast } from './context/ToastContext';
import { ApiStatusProvider } from './context/ApiStatusContext';
import { Layout, type NavScreen } from './components/Layout';
import { EmptyState } from './components/ui';
import { Login } from './screens/Login';
import { Home } from './screens/Home';
import { NewTest } from './screens/NewTest';
import { LiveRun } from './screens/LiveRun';
import { RequestResults } from './screens/RequestResults';
import { Results } from './screens/Results';
import { History } from './screens/History';
import { Settings } from './screens/Settings';
import { About } from './screens/About';
import { navigate, paths, useRoute } from './lib/router';

function Routes() {
  const { mode, session, signOut } = useSession();
  const toast = useToast();
  const route = useRoute();

  if (mode === null) return <div style={{ minHeight: '100vh' }} aria-busy="true" />; // asking the coordinator which sign-in
  if (!session) {
    // About is public, so people can read what ATLAS is before signing in
    if (route.name === 'about') return <About signedIn={false} />;
    return <Login onLogin={() => { navigate(route.name === 'notfound' ? paths.home : window.location.hash.slice(1) || paths.home); toast('Signed in. Welcome back!', 'var(--atlas-ok)'); }} />;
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
    case 'settings':
      active = 'settings';
      content = <Settings />;
      break;
    case 'about':
      active = 'about';
      content = <About signedIn />;
      break;
    default:
      content = <EmptyState title="Page not found" action={<button className="btn-ghost" onClick={() => navigate(paths.home)}>Services</button>} />;
  }

  return (
    <Layout
      active={active}
      routeKey={window.location.hash}
      onLogout={async () => {
        await signOut();
        toast('Signed out. See you next time!');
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
            <Routes />
          </ApiStatusProvider>
        </ToastProvider>
      </SessionProvider>
    </ThemeProvider>
  );
}
