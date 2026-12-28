import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';

import { api } from '../api/client';
import { AppRoutes } from '../app/App';
import { chatHistory, planList } from './fixtures';

/** Render the real route table at a path. By default the chats have no
 * messages and the home page has no plans. */
export function renderAt(path: string) {
  if (!vi.isMockFunction(api.getChat)) {
    vi.spyOn(api, 'getChat').mockResolvedValue(chatHistory());
  }
  if (!vi.isMockFunction(api.getPlanChat)) {
    vi.spyOn(api, 'getPlanChat').mockResolvedValue(chatHistory());
  }
  if (!vi.isMockFunction(api.listPlans)) {
    vi.spyOn(api, 'listPlans').mockResolvedValue(planList());
  }
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}
