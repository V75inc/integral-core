import { act, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import apiClient from '../../../api/client';
import { NativeAppNotice } from './NativeAppNotice';

vi.mock('../../../api/client', () => ({ default: { get: vi.fn() } }));

it('discards a delayed poll authorized before the click was denied', async () => {
  const permitted = { data: { notice: {
    sender: 'Synergy', linkLabel: 'Review connected entry', reason: 'Fictional reader loan', link: '/tracks/loan?entry=item',
  } } };
  let release!: () => void;
  const delayed = new Promise<typeof permitted>(resolve => {
    release = () => resolve(permitted);
  });
  const get = vi.mocked(apiClient.get);
  get.mockResolvedValueOnce(permitted)
    .mockReturnValueOnce(delayed)
    .mockResolvedValueOnce({ data: { notice: null } });
  render(<MemoryRouter><NativeAppNotice thread="private" message="notice" /></MemoryRouter>);
  const open = await screen.findByRole('button', { name: 'Review connected entry' });
  act(() => { window.dispatchEvent(new Event('synergy-progress')); });
  expect(get).toHaveBeenCalledTimes(2);
  fireEvent.click(open);
  expect(await screen.findByText('App notice unavailable')).toBeVisible();
  await act(async () => { release(); await delayed; });
  expect(screen.queryByText('Fictional reader loan')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Review connected entry' })).toBeNull();
  expect(screen.getByText('App notice unavailable')).toBeVisible();
});

it('checks the original evidence again and removes the decision if the source changes',async()=>{
  const permitted={data:{notice:{
    sender:'Synergy',reason:'Two surveys',link:'/tracks/b?entry=map',sourceLink:'/tracks/a?entry=notes',
    linkLabel:'Review connected entry',uncertainty:'Different units',nextDecision:'Can we compare?'
  }}};
  const get=vi.mocked(apiClient.get);
  get.mockResolvedValueOnce(permitted).mockResolvedValueOnce({data:{notice:null}});
  const {container}=render(<MemoryRouter><NativeAppNotice thread="private" message="another" /></MemoryRouter>);
  const source=await screen.findByRole('button',{name:'Review source'});
  expect(container).toHaveTextContent('Can we compare?');
  fireEvent.click(source);
  await vi.waitFor(()=>expect(container).toHaveTextContent('App notice unavailable'));
  expect(container).not.toHaveTextContent('Different units');
  expect(container.querySelector('button')).toBeNull();
});
