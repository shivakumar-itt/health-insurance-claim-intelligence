import { Link, NavLink, Outlet } from 'react-router-dom';

import { Icon } from '../components/Icon';
import { UrgentBanner } from '../components/UrgentBanner';
import { ChatProvider } from '../features/chat/ChatProvider';
import { strings } from '../strings';
import { routePaths } from './routes';
import './layout.css';

export function AppLayout() {
  return (
    <ChatProvider>
      <UrgentBanner />
      <header className="app-header">
        <nav className="app-header__inner" aria-label={strings.app.mainNavLabel}>
          <Link to={routePaths.home} className="app-header__brand">
            <Icon name="shield" />
            {strings.app.name}
          </Link>
          <div className="app-header__links">
            <NavLink to={routePaths.preClaim}>{strings.nav.preClaim}</NavLink>
            <NavLink to={routePaths.postClaim}>{strings.nav.postClaim}</NavLink>
          </div>
        </nav>
      </header>
      <main className="app-main">
        <Outlet />
      </main>
    </ChatProvider>
  );
}
