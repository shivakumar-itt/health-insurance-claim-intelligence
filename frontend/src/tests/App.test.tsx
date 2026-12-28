import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { api } from '../api/client';
import { strings } from '../strings';
import { renderAt } from './renderRoute';

describe('App shell', () => {
  it('renders the home page with the disclaimer, the urgent banner and both flows', async () => {
    vi.spyOn(api, 'listCases').mockResolvedValue([]);
    renderAt('/');
    expect(screen.getByRole('heading', { level: 1, name: strings.app.name })).toBeInTheDocument();
    expect(screen.getByText(strings.disclaimer.guidanceOnly)).toBeInTheDocument();
    expect(screen.getByText(strings.banner.urgentTreatment)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: strings.home.preClaimAction })).toHaveAttribute(
      'href',
      '/preclaim',
    );
    expect(screen.getByRole('link', { name: strings.home.postClaimAction })).toHaveAttribute(
      'href',
      '/postclaim',
    );
    expect(await screen.findByText(strings.cases.empty)).toBeInTheDocument();
  });

  it('has no upload control on the home screen', async () => {
    vi.spyOn(api, 'listCases').mockResolvedValue([]);
    const { container } = renderAt('/');
    await screen.findByText(strings.cases.empty);
    expect(container.querySelector('input[type="file"]')).toBeNull();
  });

  it('shows the urgent banner on every screen', () => {
    renderAt('/postclaim');
    expect(screen.getByText(strings.banner.urgentTreatment)).toBeInTheDocument();
  });

  it('shows a not-found page with a link home for unknown routes', () => {
    renderAt('/no-such-page');
    expect(screen.getByRole('heading', { name: strings.notFound.title })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: strings.notFound.backHome })).toHaveAttribute(
      'href',
      '/',
    );
  });
});
