import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { LoginPage } from './LoginPage';

const { login } = vi.hoisted(() => ({ login: vi.fn() }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ login }) }));

beforeEach(() => { login.mockReset(); });

function submit() {
  render(
    <MemoryRouter initialEntries={['/login']}>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<p>Signed in</p>} />
      </Routes>
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@example.com' } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'example-password' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
}

describe('LoginPage error classification', () => {
  it.each([undefined, 500, 502, 503, 504])('reports availability for status %s', async status => {
    login.mockRejectedValue(status
      ? { response: { status, data: { detail: 'Internal server diagnostic' } } }
      : new Error('Network error'));
    submit();
    expect(await screen.findByRole('alert')).toHaveTextContent('Sign-in is temporarily unavailable');
    expect(screen.queryByText('Invalid credentials.')).not.toBeInTheDocument();
    expect(screen.queryByText('Internal server diagnostic')).not.toBeInTheDocument();
  });

  it('reports an authoritative credential rejection', async () => {
    login.mockRejectedValue({ response: { status: 401, data: {} } });
    submit();
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid credentials.');
  });

  it.each(['detail', 'message'])('preserves a safe server %s for a client refusal', async key => {
    login.mockRejectedValue({ response: { status: 403, data: { [key]: 'Account is inactive.' } } });
    submit();
    expect(await screen.findByRole('alert')).toHaveTextContent('Account is inactive.');
  });

  it('reports throttling without blaming credentials', async () => {
    login.mockRejectedValue({ response: { status: 429 } });
    submit();
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many sign-in attempts');
  });

  it('navigates after successful authentication', async () => {
    login.mockResolvedValue(undefined);
    submit();
    expect(await screen.findByText('Signed in')).toBeInTheDocument();
    expect(login).toHaveBeenCalledWith('user@example.com', 'example-password');
  });
});
