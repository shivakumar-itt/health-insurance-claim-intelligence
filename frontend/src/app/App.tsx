import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';

import { CasePage } from '../features/cases/CasePage';
import { HomePage } from '../features/home/HomePage';
import { PlanDetailPage } from '../features/plans/PlanDetailPage';
import { PostClaimPage } from '../features/postclaim/PostClaimPage';
import { ConsistencyPage } from '../features/preclaim/ConsistencyPage';
import { PreClaimPage } from '../features/preclaim/PreClaimPage';
import { strings } from '../strings';
import { AppLayout } from './AppLayout';
import { routePaths } from './routes';

function NotFoundPage() {
  return (
    <section>
      <h1>{strings.notFound.title}</h1>
      <Link to={routePaths.home}>{strings.notFound.backHome}</Link>
    </section>
  );
}

/** Route table, separate from the router so tests can render it in a MemoryRouter. */
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<HomePage />} />
        <Route path={routePaths.preClaim} element={<PreClaimPage />} />
        <Route path={routePaths.consistency} element={<ConsistencyPage />} />
        <Route path={routePaths.postClaim} element={<PostClaimPage />} />
        <Route path={routePaths.caseDetail} element={<CasePage />} />
        <Route path={routePaths.planDetail} element={<PlanDetailPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
